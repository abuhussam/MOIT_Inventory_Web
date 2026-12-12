"""Atomic, bounded login admission for workers sharing one local state directory."""
import hashlib
import sqlite3
import threading
import time
import unicodedata
import weakref
from contextlib import contextmanager
from uuid import uuid4


class LoginGuard:
    def __init__(self, path=None, *, window=900, account_limit=5, ip_limit=40, capacity=20000):
        self.path = str(path) if path is not None else ':memory:'
        self.window, self.account_limit, self.ip_limit, self.capacity = window, account_limit, ip_limit, capacity
        self.lock = threading.RLock()
        self.memory = sqlite3.connect(':memory:', check_same_thread=False) if path is None else None
        # A demo guard lives as long as its application. Release the persistent
        # in-memory handle when the owning guard is collected, including test apps
        # that never enter the ASGI lifespan. Do not capture self in the callback.
        if self.memory is not None:
            weakref.finalize(self, self.memory.close)
        with self._connection() as db:
            db.execute('CREATE TABLE IF NOT EXISTS attempts (id TEXT PRIMARY KEY, account TEXT NOT NULL, ip TEXT NOT NULL, created REAL NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS attempts_account ON attempts(account)')
            db.execute('CREATE INDEX IF NOT EXISTS attempts_ip ON attempts(ip)')
            db.execute('CREATE INDEX IF NOT EXISTS attempts_created ON attempts(created)')

    @contextmanager
    def _connection(self):
        with self.lock:
            db = self.memory or sqlite3.connect(self.path, timeout=10)
            try:
                with db:
                    yield db
            finally:
                if self.memory is None:
                    db.close()

    @staticmethod
    def _key(value):
        normalized = unicodedata.normalize('NFKC', str(value)).strip().casefold()
        return hashlib.sha256(normalized.encode('utf-8')).hexdigest()

    def begin(self, username, ip, *, wait_seconds=0):
        # Briefly allow in-flight successful logins to release their reservations.
        # Failed attempts are never released; every retry still uses the atomic guard.
        deadline = time.monotonic() + max(0, min(wait_seconds, 2))
        while True:
            token = self._try_begin(username, ip)
            if token is not None or time.monotonic() >= deadline:
                return token
            time.sleep(0.05)

    def _try_begin(self, username, ip):
        account, address = self._key(username), self._key(ip)
        now = time.time()
        with self._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM attempts WHERE created <= ?', (now-self.window,))
            if (db.execute('SELECT COUNT(*) FROM attempts WHERE account=?', (account,)).fetchone()[0] >= self.account_limit
                    or db.execute('SELECT COUNT(*) FROM attempts WHERE ip=?', (address,)).fetchone()[0] >= self.ip_limit
                    or db.execute('SELECT COUNT(*) FROM attempts').fetchone()[0] >= self.capacity):
                return None
            token = uuid4().hex
            db.execute('INSERT INTO attempts VALUES (?,?,?,?)', (token, account, address, now))
            return token

    def succeed(self, token):
        # Only the successful reservation is released; other in-flight attempts survive.
        with self._connection() as db:
            db.execute('DELETE FROM attempts WHERE id=?', (token,))
