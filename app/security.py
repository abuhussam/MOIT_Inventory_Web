"""Exact .NET 4.5.2 cryptographic parity + zero-dependency HMAC-SHA256 JWT sessions.

Matches:
  - PasswordHasher.cs        : PBKDF2-HMAC-SHA1, salt=16B, hash=32B, iterations=10,000, Base64
                               (+ legacy empty-salt plaintext comparison for seamless upgrade)
  - ArchivePasswordHelper.cs : PBKDF2-HMAC-SHA1, salt=16B, hash=32B, iterations=100,000, Base64
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Dict, Optional, Tuple

USER_SALT_SIZE = 16
USER_HASH_SIZE = 32
USER_ITERATIONS = 10_000
MODERN_USER_ITERATIONS = 600_000
MODERN_PREFIX = "pbkdf2-sha256$600000$"
UNPROVISIONED = "!MOIT_UNPROVISIONED!"

ARCHIVE_SALT_SIZE = 16
ARCHIVE_HASH_SIZE = 32
ARCHIVE_ITERATIONS = 100_000


def create_user_password_hash(password: str, *, modern: bool = True) -> Tuple[str, str]:
    """Modern tagged hash; legacy format is reserved for synthetic Demo seeds."""
    if password is None:
        raise ValueError("كلمة المرور مطلوبة.")
    salt = secrets.token_bytes(USER_SALT_SIZE)
    dk = hashlib.pbkdf2_hmac("sha256" if modern else "sha1", password.encode("utf-8"), salt, MODERN_USER_ITERATIONS if modern else USER_ITERATIONS, dklen=USER_HASH_SIZE)
    return (MODERN_PREFIX if modern else "") + base64.b64encode(dk).decode("ascii"), base64.b64encode(salt).decode("ascii")


def verify_user_password(password: str, stored_hash: Optional[str], stored_salt: Optional[str]) -> Tuple[bool, bool]:
    """Verifies password against C# PasswordHasher format.

    Returns (is_valid, needs_legacy_upgrade).
    """
    if not password or not stored_hash or stored_hash == UNPROVISIONED:
        return False, False

    # Legacy fallback matching PasswordHasher.cs when PasswordSalt is NULL/empty
    if not stored_salt:
        if stored_hash.startswith(MODERN_PREFIX):
            return False, False
        matched = hmac.compare_digest(password.encode("utf-8"), stored_hash.encode("utf-8"))
        return matched, matched

    modern = stored_hash.startswith(MODERN_PREFIX)
    try:
        salt = base64.b64decode(stored_salt, validate=True)
        expected = base64.b64decode(stored_hash[len(MODERN_PREFIX):] if modern else stored_hash, validate=True)
    except Exception:
        return False, False

    if len(salt) != USER_SALT_SIZE or len(expected) != USER_HASH_SIZE:
        return False, False
    actual = hashlib.pbkdf2_hmac("sha256" if modern else "sha1", password.encode("utf-8"), salt, MODERN_USER_ITERATIONS if modern else USER_ITERATIONS, dklen=USER_HASH_SIZE)
    matched = hmac.compare_digest(expected, actual)
    return matched, matched and not modern


def create_archive_password_hash(password: str) -> Tuple[str, str]:
    """Returns (hash_b64, salt_b64) byte-compatible with C# ArchivePasswordHelper (100,000 iter)."""
    if not password or not password.strip():
        raise ValueError("كلمة المرور مطلوبة.")
    salt = secrets.token_bytes(ARCHIVE_SALT_SIZE)
    dk = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, ARCHIVE_ITERATIONS, dklen=ARCHIVE_HASH_SIZE)
    return base64.b64encode(dk).decode("ascii"), base64.b64encode(salt).decode("ascii")


def verify_archive_password(password: str, stored_hash: Optional[str], stored_salt: Optional[str]) -> bool:
    """Verifies folder/document password against C# ArchivePasswordHelper format."""
    if not password or not password.strip() or not stored_hash or not stored_salt:
        return False
    try:
        salt = base64.b64decode(stored_salt, validate=True)
        expected = base64.b64decode(stored_hash, validate=True)
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha1", password.encode("utf-8"), salt, ARCHIVE_ITERATIONS, dklen=ARCHIVE_HASH_SIZE)
    return hmac.compare_digest(expected, actual)


def validate_password_policy(password: str, *, minimum: int = 4) -> None:
    """Matches UsersRepository.ValidatePasswordPolicy minimum hygiene rules."""
    if not password or len(password.strip()) < minimum:
        raise ValueError(f"يجب ألا تقل كلمة المرور عن {minimum} أحرف.")
    if len(password) > 128:
        raise ValueError("كلمة المرور طويلة جداً.")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def issue_session_token(
    user_id: int,
    username: str,
    full_name: str,
    token_version: int,
    signing_secret: str,
    ttl_seconds: int,
) -> str:
    """Issues a compact HS256 JWT without external dependencies."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": int(user_id),
        "usr": username,
        "name": full_name,
        "ver": int(token_version),
        "jti": secrets.token_hex(16),
        "iat": now,
        "exp": now + int(ttl_seconds),
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_and_verify_token(token: str, signing_secret: str) -> Optional[Dict[str, Any]]:
    """Verifies HS256 signature and expiration; returns payload dict or None."""
    import re
    if not isinstance(token,str) or len(token)>8192 or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",token):
        return None
    h_b64, p_b64, s_b64 = token.split(".")
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = hmac.new(signing_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(s_b64)
        if _b64url_encode(actual_sig)!=s_b64 or not hmac.compare_digest(expected_sig,actual_sig):
            return None
        header=json.loads(_b64url_decode(h_b64).decode("utf-8"))
        payload=json.loads(_b64url_decode(p_b64).decode("utf-8"))
        if header!={"alg":"HS256","typ":"JWT"} or not isinstance(payload,dict):
            return None
        if any(type(payload.get(k)) is not int for k in ("sub","ver","iat","exp")):
            return None
        now=int(time.time())
        if payload["sub"]<=0 or payload["ver"]<0 or payload["iat"]>now+60 or payload["exp"]<=now or payload["exp"]<=payload["iat"]:
            return None
        if not isinstance(payload.get("jti"),str) or not re.fullmatch(r"[0-9a-f]{32}",payload["jti"]):
            return None
        return payload
    except (ValueError,TypeError,UnicodeError):
        return None


def build_content_disposition(disposition: str, filename: str) -> str:
    """RFC 5987/6266 safe Content-Disposition header supporting Arabic & Unicode filenames."""
    from urllib.parse import quote
    clean = (filename or "file").replace("\\", "/").rsplit("/", 1)[-1].strip() or "file"
    ext = ""
    stem = clean
    if "." in clean:
        stem, ext_part = clean.rsplit(".", 1)
        ascii_ext = "".join(ch for ch in ext_part if ch.isalnum())
        if ascii_ext:
            ext = "." + ascii_ext
    ascii_stem = "".join(ch if (32 <= ord(ch) < 127 and ch not in '"\\/;') else "_" for ch in stem).strip("_")
    ascii_fallback = (ascii_stem or "document") + ext
    utf8_encoded = quote(clean, safe="")
    return f'{disposition}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}'

def request_origin_allowed(origin,referer,host,scheme,fetch_site):
    """Same-origin browser mutations; preserve native API clients without browser headers.
    Do not trust Forwarded/X-Forwarded-Host; deployment must configure trusted proxy.
    """
    from urllib.parse import urlsplit
    def normalize(raw,*,origin_only=False):
        try:
            u=urlsplit(raw)
            if u.scheme not in ("http","https") or not u.hostname or u.username is not None or u.password is not None:
                return None
            if origin_only and (u.path not in ("","/") or u.query or u.fragment):
                return None
            if any(c.isspace() or ord(c)<32 for c in raw) or "\\" in raw:
                return None
            port=u.port if u.port is not None else (443 if u.scheme=="https" else 80)
            if not 1<=port<=65535:return None
            return (u.scheme,u.hostname.lower(),port)
        except ValueError:return None
    if fetch_site.lower() in ("cross-site","same-site"):
        return False
    target=normalize(scheme+"://"+host,origin_only=True)
    if target is None:return False
    if origin:return normalize(origin,origin_only=True)==target
    if referer:return normalize(referer)==target
    return fetch_site.lower() in ("","same-origin","none")
