"""Opt-in local recovery policy. No automatic restore or deletion."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

UTC = dt.timezone.utc
INTERVALS = {"daily": 1, "weekly": 7, "monthly": 30}


@dataclass(frozen=True)
class BackupPolicy:
    enabled: bool = False
    frequency: str = "daily"
    keep_daily: int = 7
    keep_weekly: int = 4
    keep_monthly: int = 12
    min_free_bytes: int = 1073741824
    external_dir: str = ""

    @classmethod
    def load(cls, path: Path):
        if not path.exists():
            return cls()
        if path.stat().st_size > 16384:
            raise ValueError("Backup policy too large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid backup policy")
        policy = cls(**data)
        if type(policy.enabled) is not bool or policy.frequency not in INTERVALS:
            raise ValueError("Invalid schedule")
        for n in (policy.keep_daily, policy.keep_weekly, policy.keep_monthly):
            if type(n) is not int or not 1 <= n <= 365:
                raise ValueError("Invalid retention count")
        if type(policy.min_free_bytes) is not int or policy.min_free_bytes < 1:
            raise ValueError("Invalid capacity threshold")
        if not isinstance(policy.external_dir, str) or (policy.external_dir and not Path(policy.external_dir).is_absolute()):
            raise ValueError("External directory must be absolute")
        return policy


def recorded_backups(directory: Path, database: str, now: dt.datetime):
    """Recorded SQL verification only; never claim a fresh digest or restore."""
    records = []
    for path in directory.glob("*.bak"):
        if path.is_symlink():
            continue
        meta = path.with_suffix(".bak.manifest.json")
        try:
            if meta.is_symlink() or meta.stat().st_size > 16384:
                continue
            data = json.loads(meta.read_text(encoding="utf-8"))
            when = dt.datetime.fromisoformat(data["verified_at"])
            if (data.get("version") != 1 or data["database"].casefold() != database.casefold()
                    or data["file_name"] != path.name or data["verification"] != "SQL_CHECKSUM_VERIFYONLY"
                    or not re.fullmatch(r"[0-9a-f]{64}", data["sha256"])
                    or data["size_bytes"] != path.stat().st_size or data["size_bytes"] <= 0
                    or when.tzinfo is None or when > now):
                continue
            records.append((when.astimezone(UTC), path, data))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return sorted(records, key=lambda r: (r[0],r[1].name), reverse=True)


def retention_plan(records, policy: BackupPolicy):
    """Keep newest plus representatives of recent distinct day/week/month buckets.
    Returned candidates are for owner review only; never unlink or move files.
    """
    if not records:
        return []
    keep = {records[0][1].name}
    for count, key in (
        (policy.keep_daily, lambda t: t.date()),
        (policy.keep_weekly, lambda t: t.isocalendar()[:2]),
        (policy.keep_monthly, lambda t: (t.year,t.month)),
    ):
        seen = set()
        for when,path,_ in records:
            bucket = key(when)
            if bucket not in seen and len(seen) < count:
                seen.add(bucket)
                keep.add(path.name)
    return [path.name for _,path,_ in records if path.name not in keep]


def policy_health(directory: Path, database: str, policy: BackupPolicy, now=None):
    now = now or dt.datetime.now(UTC)
    records = recorded_backups(directory,database,now)
    last = records[0][0] if records else None
    free = shutil.disk_usage(directory).free
    due = last is None or now-last >= dt.timedelta(days=INTERVALS[policy.frequency])
    warnings = []
    if due:
        warnings.append("BACKUP_OVERDUE")
    if free < policy.min_free_bytes:
        warnings.append("LOW_DISK_SPACE")
    external = "NOT_CONFIGURED"
    if policy.external_dir:
        try:
            folder = Path(policy.external_dir)
            if not folder.is_dir():
                raise OSError("missing external directory")
            # Presence is not byte-level verification or proof of a separate device.
            external = "RECORDED_MEDIA_PRESENT_UNVERIFIED" if records and (
                folder/records[0][1].name).is_file() else "MEDIA_NOT_FOUND"
        except OSError:
            external = "UNAVAILABLE"
    if external != "RECORDED_MEDIA_PRESENT_UNVERIFIED":
        warnings.append("EXTERNAL_COPY_NOT_CONFIRMED")
    return {"enabled":policy.enabled,"frequency":policy.frequency,"due":due,
            "last_recorded_verification":last.isoformat() if last else None,
            "verification_scope":"RECORDED_ONLY_NOT_REHASHED",
            "free_bytes":free,"min_free_bytes":policy.min_free_bytes,
            "retention":{"daily":policy.keep_daily,"weekly":policy.keep_weekly,"monthly":policy.keep_monthly,
                         "review_candidates":retention_plan(records,policy),"automatic_delete":False},
            "external":external,"warnings":warnings}
