"""High-Speed Arabic-Normalized Inverted Prefix Search Engine (v7.1 Turbo Search).

Provides O(1) token/prefix hash intersection with Arabic orthographic normalization
(أ/إ/آ -> ا, ة -> ه, ى -> ي, diacritics & tatweel stripped) for sub-5ms instant search
across Items, Transactions, Archive Documents, and Vehicles.
"""
from __future__ import annotations

import re
import time
from copy import deepcopy
from threading import RLock
from typing import Any, Callable, Dict, Iterable, List, Optional, Set
from .archive_acl import ArchiveACL

_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_TOKEN_SPLIT_RE = re.compile(r"[\s\-_/\\|.,:;()\[\]{}]+")


def normalize_arabic(text: str) -> str:
    """Fast Arabic & Latin search normalizer."""
    if not text:
        return ""
    s = _AR_DIACRITICS_RE.sub("", str(text).strip().lower())
    s = (
        s.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ة", "ه")
        .replace("ى", "ي")
        .replace("ؤ", "و")
        .replace("ئ", "ي")
    )
    return s


def tokenize_with_prefixes(text: str) -> Set[str]:
    norm = normalize_arabic(text)
    if not norm:
        return set()
    tokens = set()
    for raw_tok in _TOKEN_SPLIT_RE.split(norm):
        if not raw_tok:
            continue
        tokens.add(raw_tok)
        # Index prefixes (length 2..12) for instant prefix matching
        max_len = min(len(raw_tok), 12)
        for k in range(2, max_len + 1):
            tokens.add(raw_tok[:k])
    return tokens


class InvertedPrefixIndex:
    """Thread-safe in-memory inverted prefix index with TTL refresh."""

    def __init__(self, ttl_seconds: float = 30.0):
        self.ttl_seconds = ttl_seconds
        self._lock = RLock()
        self._generation = 0
        self._built_at: float = 0.0
        self._records: List[Dict[str, Any]] = []
        self._norm_blobs: List[str] = []
        self._postings: Dict[str, Set[int]] = {}

    def invalidate(self) -> None:
        with self._lock:
            self._generation += 1
            self._built_at = 0.0

    def is_stale(self) -> bool:
        with self._lock:
            return self._built_at <= 0.0 or (time.monotonic() - self._built_at) > self.ttl_seconds

    def ensure(self, loader, text_fn):
        """One refresh per scope; an invalidation cannot be lost during loading."""
        with self._lock:
            if self.is_stale():
                self.rebuild(loader(), text_fn)

    def rebuild(self, records: Iterable[Dict[str, Any]], text_fn: Callable[[Dict[str, Any]], str]) -> None:
        with self._lock:
            self._rebuild(records, text_fn)

    def _rebuild(self, records, text_fn):
        recs = deepcopy(list(records))
        blobs: List[str] = []
        postings: Dict[str, Set[int]] = {}
        for idx, rec in enumerate(recs):
            raw = text_fn(rec)
            blobs.append(normalize_arabic(raw))
            for tok in tokenize_with_prefixes(raw):
                bucket = postings.get(tok)
                if bucket is None:
                    postings[tok] = {idx}
                else:
                    bucket.add(idx)
        self._records = recs
        self._norm_blobs = blobs
        self._postings = postings
        self._built_at = time.monotonic()

    def search(self, query: str, limit: int = 25) -> List[Dict[str, Any]]:
        with self._lock:
            return deepcopy(self._search(query, limit))

    def _search(self, query: str, limit: int):
        q_norm = normalize_arabic(query)
        if not q_norm:
            return self._records[:limit]
        terms = [t for t in _TOKEN_SPLIT_RE.split(q_norm) if t]
        if not terms:
            return self._records[:limit]

        candidate_ids: Optional[Set[int]] = None
        for t in terms:
            key = t[:12]
            hits = self._postings.get(key)
            if hits is not None:
                candidate_ids = set(hits) if candidate_ids is None else (candidate_ids & hits)
                if not candidate_ids:
                    break
            else:
                # Fallback substring match only when term is 1 char or mid-word
                sub_hits = {i for i, blob in enumerate(self._norm_blobs) if t in blob}
                candidate_ids = sub_hits if candidate_ids is None else (candidate_ids & sub_hits)
                if not candidate_ids:
                    break

        if not candidate_ids:
            # Mid-word substring fallback across normalized blobs (e.g. searching "40" in "15W-40")
            matched = [self._records[i] for i, blob in enumerate(self._norm_blobs) if all(t in blob for t in terms)]
            return matched[:limit]

        # Prefix buckets are capped at 12 characters. Match the rest before limiting.
        long_terms = [term for term in terms if len(term)>12]
        if long_terms:
            candidate_ids = {i for i in candidate_ids if all(t in self._norm_blobs[i] for t in long_terms)}
        ordered = sorted(candidate_ids)
        return [self._records[i] for i in ordered[:limit]]


class TurboSearchService:
    """Multi-entity instant search facade backed by InvertedPrefixIndex per domain."""

    def __init__(self, master_svc, ops_svc, archive_svc, ttl_seconds: float = 20.0):
        self.master_svc = master_svc
        self.ops_svc = ops_svc
        self.archive_svc = archive_svc
        self.indexes: Dict[str, InvertedPrefixIndex] = {
            "items": InvertedPrefixIndex(ttl_seconds=ttl_seconds),
            "transactions": InvertedPrefixIndex(ttl_seconds=ttl_seconds),
            "archive": InvertedPrefixIndex(ttl_seconds=ttl_seconds),
            "vehicles": InvertedPrefixIndex(ttl_seconds=ttl_seconds),
        }

    def invalidate_all(self) -> None:
        for idx in self.indexes.values():
            idx.invalidate()

    def _ensure_index(self, scope: str, can_view_secret: bool = False) -> InvertedPrefixIndex:
        if scope == "archive":
            raise ValueError("Archive search requires a principal-specific index.")
        idx = self.indexes[scope]
        if scope == "items":
            idx.ensure(lambda: self.master_svc.list_items(include_inactive=False),
                       lambda r: f"{r.get('item_code','')} {r.get('item_name','')} {r.get('category_path','')} {r.get('unit_name','')}")
        elif scope == "transactions":
            idx.ensure(lambda: self.ops_svc.list_transactions(include_cancelled=True, limit=1500),
                       lambda r: f"{r.get('trans_no','')} {r.get('trans_type_ar','')} {r.get('from_store','')} {r.get('to_store','')} {r.get('ordered_by','')} {r.get('notes','')}")
        elif scope == "vehicles":
            idx.ensure(self.master_svc.list_vehicles,
                       lambda r: f"{r.get('unique_no','')} {r.get('plate_no','')} {r.get('vehicle_type','')} {r.get('model','')}")
        return idx

    def instant_search(
        self,
        query: str,
        scope: str = "all",
        limit: int = 12,
        permissions: Optional[Dict[str, Dict[str, Any]]] = None,
        actor_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        perms = permissions or {}

        def _can(screen: str) -> bool:
            if not perms:
                return False
            for k, v in perms.items():
                if k.lower() == screen.lower():
                    return bool(v.get("can_view", False))
            return False

        can_secret = _can("ArchiveSecret")
        scopes = ["items", "transactions", "archive", "vehicles"] if scope == "all" else [scope]
        results: List[Dict[str, Any]] = []

        for sc in scopes:
            if sc not in self.indexes:
                continue
            if sc == "items" and not _can("Items"):
                continue
            if sc == "transactions" and not _can("Transactions"):
                continue
            if sc == "archive" and not _can("Archive"):
                continue
            if sc == "vehicles" and not (_can("Vehicles") or _can("TransactionLookups")):
                continue

            if sc == "archive":
                if actor_id is None:
                    continue
                # Never reuse a shared document index across different principals.
                acl = ArchiveACL(self.archive_svc.store, actor_id)
                idx = InvertedPrefixIndex()
                rows = self.archive_svc.list_documents(can_view_secret=can_secret, acl=acl)
                idx.rebuild(rows, lambda r: f"{r.get('document_no','')} {r.get('title','')} {r.get('document_type','')} {r.get('entity_name','')} {r.get('folder_path','')}")
            else:
                idx = self._ensure_index(sc, can_view_secret=can_secret)
            hits = idx.search(query, limit=limit)
            for h in hits:
                if sc == "archive" and not can_secret and h.get("confidentiality") in ("سري", "سري للغاية"):
                    continue
                if sc == "items":
                    results.append({
                        "type": "item", "type_ar": "صنف", "screen": "Items",
                        "id": h["item_id"], "code": h.get("item_code", ""),
                        "title": h.get("item_name", ""), "subtitle": f"{h.get('category_path','')} · {h.get('unit_name','')}",
                    })
                elif sc == "transactions":
                    results.append({
                        "type": "transaction", "type_ar": f"سند {h.get('trans_type_ar','')}", "screen": "Transactions",
                        "id": h["trans_id"], "code": h.get("trans_no", ""),
                        "title": f"{h.get('trans_no','')} — {h.get('ordered_by') or h.get('from_store') or h.get('to_store') or ''}",
                        "subtitle": f"{h.get('trans_date','')} · {h.get('from_store') or h.get('to_store') or ''}",
                    })
                elif sc == "archive":
                    results.append({
                        "type": "archive", "type_ar": "وثيقة أرشيف", "screen": "Archive",
                        "id": h["document_id"], "code": h.get("document_no", ""),
                        "title": h.get("title", ""), "subtitle": f"{h.get('folder_path','')} · {h.get('confidentiality','')}",
                    })
                elif sc == "vehicles":
                    results.append({
                        "type": "vehicle", "type_ar": "مركبة", "screen": "TransactionLookups",
                        "id": h["vehicle_id"], "code": h.get("unique_no", ""),
                        "title": f"{h.get('unique_no','')} — {h.get('vehicle_type','')}",
                        "subtitle": f"{h.get('model','')} · {h.get('plate_no','')}",
                    })

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "ok": True,
            "query": query,
            "count": len(results[:limit]),
            "elapsed_ms": elapsed_ms,
            "items": results[:limit],
        }
