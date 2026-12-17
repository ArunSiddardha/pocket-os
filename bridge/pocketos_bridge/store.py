"""SQLite storage: paired devices, tasks, notes, articles and replay protection."""
import hashlib
import json
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, name TEXT, token_hash TEXT UNIQUE, can_chat INTEGER,
  created REAL, last_seen REAL, status TEXT, revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS pairing(id INTEGER PRIMARY KEY CHECK(id=1), code_hash TEXT, salt TEXT, expires REAL,
  tries INTEGER, can_chat INTEGER);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, title TEXT, due TEXT, done INTEGER DEFAULT 0,
  created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, title TEXT, body TEXT, rev INTEGER DEFAULT 1,
  created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, title TEXT, source TEXT, body TEXT, summary TEXT,
  created REAL);
CREATE TABLE IF NOT EXISTS ops(device TEXT, op_id TEXT, request TEXT, status INTEGER, response TEXT, created REAL,
  PRIMARY KEY(device, op_id));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, device TEXT, kind TEXT, state TEXT, ref TEXT, result TEXT,
  created REAL, updated REAL);
"""
PAIR_SECONDS = 120
PAIR_TRIES = 5


def _hash(value: str, salt: str = "") -> str:
    return hashlib.sha256((salt + value).encode()).hexdigest()


def new_id() -> str:
    return secrets.token_hex(6)


class Store:
    def __init__(self, path=None):
        config.ensure_data()
        self.path = str(path or config.DATA / "pocketos.db")
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        import os
        os.chmod(self.path, 0o600)

    @contextmanager
    def tx(self):
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def rows(self, sql, *args):
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def row(self, sql, *args):
        r = self.rows(sql, *args)
        return r[0] if r else None

    # ---- pairing
    def start_pairing(self, can_chat: bool) -> str:
        code = f"{secrets.randbelow(10**6):06d}"
        salt = secrets.token_hex(8)
        with self.tx() as db:
            db.execute("INSERT OR REPLACE INTO pairing VALUES(1,?,?,?,0,?)",
                       (_hash(code, salt), salt, time.time() + PAIR_SECONDS, int(can_chat)))
        return code

    def finish_pairing(self, code: str, name: str):
        """Returns (device_id, token) or None. Every wrong attempt counts, and the code works once."""
        with self.tx() as db:
            p = db.execute("SELECT * FROM pairing WHERE id=1").fetchone()
            if not p or p["expires"] < time.time() or p["tries"] >= PAIR_TRIES:
                return None
            if not secrets.compare_digest(p["code_hash"], _hash(code, p["salt"])):
                db.execute("UPDATE pairing SET tries=tries+1 WHERE id=1")
                return None
            db.execute("DELETE FROM pairing")
            token, did = secrets.token_urlsafe(32), new_id()
            db.execute("INSERT INTO devices(id,name,token_hash,can_chat,created) VALUES(?,?,?,?,?)",
                       (did, name[:40], _hash(token), p["can_chat"], time.time()))
            return did, token

    def device_for(self, token: str):
        d = self.row("SELECT * FROM devices WHERE token_hash=? AND revoked=0", _hash(token))
        if d:
            with self.tx() as db:
                db.execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), d["id"]))
        return d

    # ---- replay protection: the same op_id always gets the first answer back
    def replay(self, device: str, op_id: str, request: dict):
        r = self.row("SELECT * FROM ops WHERE device=? AND op_id=?", device, op_id)
        if not r:
            return None
        if r["request"] != json.dumps(request, sort_keys=True):
            return 409, {"error": "This change ID was already used for something else."}
        return r["status"], json.loads(r["response"])

    def remember(self, db, device: str, op_id: str, request: dict, status: int, response: dict) -> None:
        db.execute("INSERT OR REPLACE INTO ops VALUES(?,?,?,?,?,?)",
                   (device, op_id, json.dumps(request, sort_keys=True), status, json.dumps(response), time.time()))
        db.execute("DELETE FROM ops WHERE created<?", (time.time() - 30 * 86400,))
