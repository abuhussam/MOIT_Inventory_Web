"""Configuration loader and runtime security state (signing secret + token_version).

Preserves `config.local.json` outside release ZIPs, matching MOIT_Trademark_AI v18.1 hygiene.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config.local.json"
DEFAULT_RUNTIME_STATE_PATH = BASE_DIR / "runtime_security_state.json"


@dataclass
class SqlServerConfig:
    server: str = r".\SQLEXPRESS"
    database: str = "LocalInventoryDB"
    driver: str = "ODBC Driver 17 for SQL Server"
    trusted_connection: bool = True
    username: str = ""
    password: str = ""
    encrypt: str = "no"
    trust_server_certificate: str = "yes"
    timeout_seconds: int = 15

    def resolve_driver(self) -> str:
        """Auto-detect the best installed SQL Server ODBC driver on Windows."""
        try:
            import pyodbc  # type: ignore
            installed = list(pyodbc.drivers())
        except Exception:
            return self.driver
        if not installed:
            return self.driver
        if self.driver in installed:
            return self.driver
        preferred = [
            "ODBC Driver 18 for SQL Server",
            "ODBC Driver 17 for SQL Server",
            "ODBC Driver 13 for SQL Server",
            "ODBC Driver 11 for SQL Server",
            "SQL Server Native Client 11.0",
            "SQL Server",
        ]
        for cand in preferred:
            if cand in installed:
                return cand
        for drv in installed:
            if "sql server" in drv.lower():
                return drv
        return self.driver

    def build_connection_string(self) -> str:
        drv = self.resolve_driver()
        parts = [
            f"DRIVER={{{drv}}}",
            f"SERVER={self.server}",
            f"DATABASE={self.database}",
            f"Connection Timeout={self.timeout_seconds}",
        ]
        # Legacy built-in Windows "SQL Server" driver rejects Encrypt/TrustServerCertificate keys
        if drv.lower() != "sql server":
            parts.append(f"Encrypt={self.encrypt}")
            parts.append(f"TrustServerCertificate={self.trust_server_certificate}")
        if self.trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={self.username}")
            parts.append(f"PWD={self.password}")
        return ";".join(parts) + ";"


@dataclass
class AppSettings:
    app_name: str = "نظام إدارة المخازن والأرشفة الإلكتروني"
    org_name: str = "نظام إدارة المخازن والأرشفة الإلكترونية"
    mode: str = "sqlserver"  # "sqlserver" | "demo"
    host: str = "0.0.0.0"
    port: int = 8090
    session_ttl_hours: int = 12
    cookie_name: str = "moit_inv_session"
    cookie_secure: bool = False  # True behind HTTPS reverse proxy
    sql: SqlServerConfig = field(default_factory=SqlServerConfig)
    allowed_hosts: tuple[str,...] = ()  # Explicit deployment allowlist; empty preserves existing LAN URLs.
    record_scope_pilot: dict = field(default_factory=dict)  # API-only read pilot; disabled by default.


class SecurityStateStore:
    """Manages JWT signing secret rotation and per-user token_version revocation."""

    def __init__(self, state_path: Path = DEFAULT_RUNTIME_STATE_PATH):
        self.state_path = state_path
        self._signing_secret: str = ""
        self._token_versions: Dict[str, int] = {}
        self._revoked_sessions: Dict[str, int] = {}
        with self._state_lock():
            self._load_or_init()

    @contextmanager
    def _state_lock(self):
        # A separate inode remains stable when the JSON file is atomically replaced.
        with self.state_path.with_suffix(".lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt
                if lock.tell() == 0:
                    lock.write(b"0")
                    lock.flush()
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _load_or_init(self) -> None:
        if self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                self._signing_secret = str(data.get("signing_secret") or "")
                self._token_versions = {
                    str(k): int(v) for k, v in (data.get("token_versions") or {}).items()
                }
                now = int(time.time())
                self._revoked_sessions = {str(k): int(v) for k, v in
                                          (data.get("revoked_sessions") or {}).items() if int(v) >= now}
            except (ValueError, TypeError, AttributeError) as exc:
                raise RuntimeError("تعذر قراءة ملف حالة الجلسات. افحص الملف قبل تشغيل الخادم.") from exc
        else:
            self._signing_secret = ""
            self._token_versions = {}
            self._revoked_sessions = {}
        # Retire the signing key distributed in the original v18.1 archive.
        if not self._signing_secret or hashlib.sha256(self._signing_secret.encode()).hexdigest() == "de085a133c77099926eb0e0fa4ff36ba6f00aed8778b0247ffe489b6a18a889e":
            self._signing_secret = secrets.token_urlsafe(48)
            self._persist()

    def _persist(self) -> None:
        payload = {
            "signing_secret": self._signing_secret,
            "token_versions": self._token_versions,
            "revoked_sessions": self._revoked_sessions,
        }
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.state_path.parent,
                                         prefix=".session-", delete=False) as stream:
            tmp = Path(stream.name)
            try:
                json.dump(payload, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            os.replace(tmp, self.state_path)
        finally:
            tmp.unlink(missing_ok=True)

    @property
    def signing_secret(self) -> str:
        with self._state_lock():
            self._load_or_init()
            return self._signing_secret

    def read_verified_session(self, token: str):
        """Check signature, revocation and account generation in one fresh snapshot."""
        from .security import decode_and_verify_token
        with self._state_lock():
            self._load_or_init()
            payload = decode_and_verify_token(token, self._signing_secret)
            if not payload or payload["jti"] in self._revoked_sessions:
                return None, None
            return payload, int(self._token_versions.get(str(payload["sub"]), 1))

    def get_token_version(self, user_id: int) -> int:
        with self._state_lock():
            self._load_or_init()
            return int(self._token_versions.get(str(user_id), 1))

    def bump_token_version(self, user_id: int) -> int:
        with self._state_lock():
            self._load_or_init()
            new_ver = self._token_versions.get(str(user_id), 1) + 1
            self._token_versions[str(user_id)] = new_ver
            self._persist()
            return new_ver

    def is_session_revoked(self, jti: str) -> bool:
        with self._state_lock():
            self._load_or_init()
            return not jti or jti in self._revoked_sessions

    def revoke_session(self, jti: str, expires: int) -> None:
        with self._state_lock():
            self._load_or_init()
            if jti and expires >= int(time.time()):
                self._revoked_sessions[jti] = expires
                self._persist()

    def rotate_signing_secret(self) -> None:
        with self._state_lock():
            self._load_or_init()
            self._signing_secret = secrets.token_urlsafe(48)
            self._persist()


def load_settings(config_path: Path | None = None) -> AppSettings:
    path = config_path or Path(os.environ.get("MOIT_INV_CONFIG", str(DEFAULT_CONFIG_PATH)))
    env_mode = (os.environ.get("MOIT_INV_MODE") or os.environ.get("MOIT_MODE") or "").strip().lower()
    if not path.exists():
        settings = AppSettings(mode=env_mode or "sqlserver")
        return settings

    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    hosts=raw.get("allowed_hosts",[])
    if not isinstance(hosts,list) or any(not isinstance(h,str) or not h.strip() or h=="*" for h in hosts):
        raise ValueError("allowed_hosts must contain explicit host names or IP addresses")
    sql_raw = raw.get("sql") or {}
    sql_cfg = SqlServerConfig(
        server=str(sql_raw.get("server", SqlServerConfig.server)),
        database=str(sql_raw.get("database", SqlServerConfig.database)),
        driver=str(sql_raw.get("driver", SqlServerConfig.driver)),
        trusted_connection=bool(sql_raw.get("trusted_connection", True)),
        username=str(sql_raw.get("username", "")),
        password=str(sql_raw.get("password", "")),
        encrypt=str(sql_raw.get("encrypt", "no")),
        trust_server_certificate=str(sql_raw.get("trust_server_certificate", "yes")),
        timeout_seconds=int(sql_raw.get("timeout_seconds", 15)),
    )
    return AppSettings(
        app_name=str(raw.get("app_name", AppSettings.app_name)),
        org_name=str(raw.get("org_name", AppSettings.org_name)),
        mode=env_mode or str(raw.get("mode", "sqlserver")).lower(),
        host=str(raw.get("host", "0.0.0.0")),
        port=int(raw.get("port", 8090)),
        session_ttl_hours=int(raw.get("session_ttl_hours", 12)),
        cookie_name=str(raw.get("cookie_name", "moit_inv_session")),
        cookie_secure=bool(raw.get("cookie_secure", False)),
        sql=sql_cfg,
        allowed_hosts=tuple(h.strip() for h in hosts),
        record_scope_pilot=raw.get("record_scope_pilot", {}),
    )
