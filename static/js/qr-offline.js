/* Pure Offline ISO/IEC 18004 QR Code Generator (Byte Mode, ECC Level M, Versions 1..10)
 * Zero external CDN dependencies — works 100% offline on Ministry LAN.
 * Exposes window.OfflineQR: { encodeMatrix, toSvg, shortHash, buildVerificationBadge }
 */
(() => {
  'use strict';

  // GF(256) with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11d)
  const GF_EXP = new Uint8Array(512);
  const GF_LOG = new Uint8Array(256);
  (() => {
    let x = 1;
    for (let i = 0; i < 255; i++) {
      GF_EXP[i] = x;
      GF_LOG[x] = i;
      x <<= 1;
      if (x & 0x100) x ^= 0x11d;
    }
    for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
  })();

  function gfMul(a, b) {
    if (a === 0 || b === 0) return 0;
    return GF_EXP[GF_LOG[a] + GF_LOG[b]];
  }

  function rsGeneratorPoly(ecLen) {
    let poly = [1];
    for (let i = 0; i < ecLen; i++) {
      const next = new Array(poly.length + 1).fill(0);
      const factor = GF_EXP[i];
      for (let j = 0; j < poly.length; j++) {
        next[j] ^= poly[j];
        next[j + 1] ^= gfMul(poly[j], factor);
      }
      poly = next;
    }
    return poly;
  }

  function rsComputeRemainder(data, ecLen) {
    const gen = rsGeneratorPoly(ecLen);
    const res = new Array(ecLen).fill(0);
    for (let i = 0; i < data.length; i++) {
      const factor = data[i] ^ res[0];
      res.shift();
      res.push(0);
      if (factor !== 0) {
        for (let j = 0; j < ecLen; j++) {
          res[j] ^= gfMul(gen[j + 1], factor);
        }
      }
    }
    return res;
  }

  // Version table for ECC Level M (Versions 1..10):
  // [version, totalDataCodewords, ecPerBlock, [[numBlocks, dataPerBlock], ...], alignmentPositions]
  const VERSION_M = [
    null,
    [1,  16, 10, [[1, 16]], []],
    [2,  28, 16, [[1, 28]], [6, 18]],
    [3,  44, 26, [[1, 44]], [6, 22]],
    [4,  64, 18, [[2, 32]], [6, 26]],
    [5,  86, 24, [[2, 43]], [6, 30]],
    [6,  108, 16, [[4, 27]], [6, 34]],
    [7,  124, 18, [[4, 31]], [6, 22, 38]],
    [8,  154, 22, [[2, 38], [2, 39]], [6, 24, 42]],
    [9,  182, 22, [[3, 36], [2, 37]], [6, 26, 46]],
    [10, 216, 26, [[4, 43], [1, 44]], [6, 28, 50]],
  ];

  // Precomputed 15-bit format info for ECC Level M (00) + masks 0..7 (with XOR mask 0x5412)
  const FORMAT_INFO_M = [
    0x5412, 0x5125, 0x5E7C, 0x5B4B, 0x45F9, 0x40CE, 0x4F97, 0x4AA0,
  ];

  // Precomputed 18-bit version info for Versions 7..10
  const VERSION_INFO = {
    7: 0x07C94,
    8: 0x085BC,
    9: 0x09A99,
    10: 0x0A4D3,
  };

  function utf8Bytes(str) {
    if (typeof TextEncoder !== 'undefined') {
      return Array.from(new TextEncoder().encode(str));
    }
    const out = [];
    for (let i = 0; i < str.length; i++) {
      let c = str.charCodeAt(i);
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 0x3F));
      else out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 0x3F), 0x80 | (c & 0x3F));
    }
    return out;
  }

  function chooseVersion(byteLen) {
    for (let v = 1; v <= 10; v++) {
      const cap = VERSION_M[v][1];
      const countBits = v <= 9 ? 8 : 16;
      const neededBits = 4 + countBits + byteLen * 8;
      if (neededBits <= cap * 8) return v;
    }
    return 10;
  }

  function buildCodewords(bytes, version) {
    const [, totalData, ecPerBlock, blockGroups] = VERSION_M[version];
    const countBits = version <= 9 ? 8 : 16;
    const maxBytes = Math.floor((totalData * 8 - 4 - countBits) / 8);
    const clipped = bytes.slice(0, maxBytes);

    const bits = [];
    const pushBits = (val, len) => {
      for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
    };

    // Byte mode indicator = 0100
    pushBits(0b0100, 4);
    pushBits(clipped.length, countBits);
    for (const b of clipped) pushBits(b, 8);

    const totalBits = totalData * 8;
    const termLen = Math.min(4, totalBits - bits.length);
    for (let i = 0; i < termLen; i++) bits.push(0);
    while (bits.length % 8 !== 0) bits.push(0);

    const data = [];
    for (let i = 0; i < bits.length; i += 8) {
      let byte = 0;
      for (let j = 0; j < 8; j++) byte = (byte << 1) | bits[i + j];
      data.push(byte);
    }
    const padBytes = [0xEC, 0x11];
    let pIdx = 0;
    while (data.length < totalData) {
      data.push(padBytes[pIdx % 2]);
      pIdx++;
    }

    // Split into RS blocks & interleave
    const dataBlocks = [];
    const ecBlocks = [];
    let offset = 0;
    for (const [numBlocks, blockDataLen] of blockGroups) {
      for (let b = 0; b < numBlocks; b++) {
        const blk = data.slice(offset, offset + blockDataLen);
        offset += blockDataLen;
        dataBlocks.push(blk);
        ecBlocks.push(rsComputeRemainder(blk, ecPerBlock));
      }
    }

    const out = [];
    const maxDataLen = Math.max(...dataBlocks.map((b) => b.length));
    for (let i = 0; i < maxDataLen; i++) {
      for (const blk of dataBlocks) {
        if (i < blk.length) out.push(blk[i]);
      }
    }
    for (let i = 0; i < ecPerBlock; i++) {
      for (const ec of ecBlocks) out.push(ec[i]);
    }
    return out;
  }

  function createMatrix(version) {
    const size = version * 4 + 17;
    const mat = Array.from({ length: size }, () => new Array(size).fill(false));
    const isFunc = Array.from({ length: size }, () => new Array(size).fill(false));

    const setFunc = (r, c, val) => {
      if (r >= 0 && r < size && c >= 0 && c < size) {
        mat[r][c] = val;
        isFunc[r][c] = true;
      }
    };

    const drawFinder = (r0, c0) => {
      for (let dr = -1; dr <= 7; dr++) {
        for (let dc = -1; dc <= 7; dc++) {
          const r = r0 + dr;
          const c = c0 + dc;
          if (r < 0 || r >= size || c < 0 || c >= size) continue;
          const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
          const onBorder = dr === 0 || dr === 6 || dc === 0 || dc === 6;
          const inCenter = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
          setFunc(r, c, inOuter && (onBorder || inCenter));
        }
      }
    };

    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    // Timing patterns
    for (let i = 8; i < size - 8; i++) {
      setFunc(6, i, i % 2 === 0);
      setFunc(i, 6, i % 2 === 0);
    }

    // Alignment patterns
    const alignPos = VERSION_M[version][4];
    for (const r of alignPos) {
      for (const c of alignPos) {
        if (isFunc[r][c]) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const dist = Math.max(Math.abs(dr), Math.abs(dc));
            setFunc(r + dr, c + dc, dist !== 1);
          }
        }
      }
    }

    // Reserve format info areas & dark module
    for (let i = 0; i <= 8; i++) {
      if (!isFunc[8][i]) setFunc(8, i, false);
      if (!isFunc[i][8]) setFunc(i, 8, false);
    }
    for (let i = size - 8; i < size; i++) {
      setFunc(8, i, false);
      setFunc(i, 8, false);
    }
    setFunc(size - 8, 8, true);

    // Version info for versions >= 7
    if (version >= 7) {
      const vBits = VERSION_INFO[version];
      for (let i = 0; i < 18; i++) {
        const bit = ((vBits >> i) & 1) === 1;
        const a = Math.floor(i / 3);
        const b = size - 11 + (i % 3);
        setFunc(a, b, bit);
        setFunc(b, a, bit);
      }
    }

    return { size, mat, isFunc };
  }

  function applyMask(mat, isFunc, maskIdx) {
    const size = mat.length;
    const out = mat.map((row) => row.slice());
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        if (isFunc[r][c]) continue;
        let flip = false;
        switch (maskIdx) {
          case 0: flip = (r + c) % 2 === 0; break;
          case 1: flip = r % 2 === 0; break;
          case 2: flip = c % 3 === 0; break;
          case 3: flip = (r + c) % 3 === 0; break;
          case 4: flip = (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0; break;
          case 5: flip = ((r * c) % 2) + ((r * c) % 3) === 0; break;
          case 6: flip = (((r * c) % 2) + ((r * c) % 3)) % 2 === 0; break;
          case 7: flip = (((r + c) % 2) + ((r * c) % 3)) % 2 === 0; break;
        }
        if (flip) out[r][c] = !out[r][c];
      }
    }
    return out;
  }

  function writeFormatInfo(mat, maskIdx) {
    const size = mat.length;
    const bits = FORMAT_INFO_M[maskIdx];
    const bitAt = (i) => ((bits >> i) & 1) === 1;

    // Top-left around finder
    const coords1 = [
      [8, 0], [8, 1], [8, 2], [8, 3], [8, 4], [8, 5], [8, 7], [8, 8],
      [7, 8], [5, 8], [4, 8], [3, 8], [2, 8], [1, 8], [0, 8],
    ];
    for (let i = 0; i < 15; i++) {
      const [r, c] = coords1[i];
      mat[r][c] = bitAt(14 - i);
    }
    // Bottom-left & top-right
    for (let i = 0; i < 7; i++) mat[size - 1 - i][8] = bitAt(14 - i);
    for (let i = 0; i < 8; i++) mat[8][size - 8 + i] = bitAt(7 - i);
  }

  function penaltyScore(mat) {
    const n = mat.length;
    let score = 0;
    // Rule 1: adjacent same-color runs >= 5
    for (let r = 0; r < n; r++) {
      let run = 1;
      for (let c = 1; c < n; c++) {
        if (mat[r][c] === mat[r][c - 1]) run++;
        else { if (run >= 5) score += 3 + (run - 5); run = 1; }
      }
      if (run >= 5) score += 3 + (run - 5);
    }
    for (let c = 0; c < n; c++) {
      let run = 1;
      for (let r = 1; r < n; r++) {
        if (mat[r][c] === mat[r - 1][c]) run++;
        else { if (run >= 5) score += 3 + (run - 5); run = 1; }
      }
      if (run >= 5) score += 3 + (run - 5);
    }
    // Rule 2: 2x2 blocks
    for (let r = 0; r < n - 1; r++) {
      for (let c = 0; c < n - 1; c++) {
        const v = mat[r][c];
        if (v === mat[r][c + 1] && v === mat[r + 1][c] && v === mat[r + 1][c + 1]) score += 3;
      }
    }
    return score;
  }

  function encodeMatrix(text) {
    const bytes = utf8Bytes(String(text || 'INV-SYS'));
    const version = chooseVersion(bytes.length);
    const codewords = buildCodewords(bytes, version);
    const { size, mat, isFunc } = createMatrix(version);

    // Place data bits in upward/downward zigzag
    let bitIdx = 0;
    const totalBits = codewords.length * 8;
    let upward = true;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (let step = 0; step < size; step++) {
        const r = upward ? size - 1 - step : step;
        for (let j = 0; j < 2; j++) {
          const c = right - j;
          if (!isFunc[r][c]) {
            let bit = false;
            if (bitIdx < totalBits) {
              const cw = codewords[bitIdx >> 3];
              bit = ((cw >> (7 - (bitIdx & 7))) & 1) === 1;
            }
            mat[r][c] = bit;
            bitIdx++;
          }
        }
      }
      upward = !upward;
    }

    // Evaluate masks 0..7 and pick lowest penalty
    let bestMat = null;
    let bestScore = Infinity;
    for (let m = 0; m < 8; m++) {
      const candidate = applyMask(mat, isFunc, m);
      writeFormatInfo(candidate, m);
      const sc = penaltyScore(candidate);
      if (sc < bestScore) {
        bestScore = sc;
        bestMat = candidate;
      }
    }
    return bestMat;
  }

  function toSvg(text, opts = {}) {
    const sizePx = opts.size || 96;
    const dark = opts.dark || '#0F172A';
    const light = opts.light || '#FFFFFF';
    const quiet = 3;
    const mat = encodeMatrix(text);
    const n = mat.length;
    const total = n + quiet * 2;
    let d = '';
    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        if (mat[r][c]) {
          d += `M${c + quiet},${r + quiet}h1v1h-1z`;
        }
      }
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${total} ${total}" width="${sizePx}" height="${sizePx}" shape-rendering="crispEdges" role="img" aria-label="QR Verification Code"><rect width="${total}" height="${total}" fill="${light}"/><path d="${d}" fill="${dark}"/></svg>`;
  }

  function shortHash(text) {
    let h = 0x811c9dc5;
    const s = String(text || '');
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
    return 'INV-' + ((h >>> 0).toString(16).toUpperCase().padStart(8, '0'));
  }

  function buildVerificationBadge(payloadText, caption = 'تحقق إلكتروني رسمي') {
    const code = shortHash(payloadText);
    const fullPayload = `${payloadText}|SIG:${code}`;
    const svg = toSvg(fullPayload, { size: 84 });
    return `
      <div class="qr-verify-box" style="display:inline-flex;align-items:center;gap:10px;border:1px solid #CBD5E1;border-radius:8px;padding:6px 10px;background:#FFFFFF;">
        <div style="line-height:0;">${svg}</div>
        <div style="text-align:right;font-size:11px;line-height:1.5;color:#334155;">
          <div style="font-weight:700;color:#0F172A;">${caption}</div>
          <div style="font-family:monospace;font-weight:700;color:#0F766E;">${code}</div>
          <div style="font-size:10px;color:#64748B;">مولّد محلياً (Offline QR)</div>
        </div>
      </div>`;
  }

  window.OfflineQR = {
    encodeMatrix,
    toSvg,
    shortHash,
    buildVerificationBadge,
  };
})();
