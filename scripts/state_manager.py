"""Lightweight SQLite state, isolated per session_id.

Stores only minimal metadata (timestamps, counters, opaque keys) - never source
code, credentials or transcripts. Corrupted databases are moved aside and
recreated; every public method degrades to a safe default instead of raising.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY, started_at REAL NOT NULL, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS fired (
    session_id TEXT NOT NULL, rule TEXT NOT NULL, key TEXT NOT NULL, ts REAL NOT NULL,
    PRIMARY KEY (session_id, rule, key));
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '', ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ev_idx ON events (session_id, kind, ts);
CREATE TABLE IF NOT EXISTS agents (
    session_id TEXT NOT NULL, agent_id TEXT NOT NULL, started_at REAL NOT NULL,
    stopped_at REAL, PRIMARY KEY (session_id, agent_id));
CREATE TABLE IF NOT EXISTS kv (
    session_id TEXT NOT NULL, k TEXT NOT NULL, v TEXT NOT NULL, PRIMARY KEY (session_id, k));
"""


def default_state_dir() -> Path:
    if os.environ.get("FPWJ_STATE_DIR"):  # same dir for hooks and the user-configured status line
        return Path(os.environ["FPWJ_STATE_DIR"])
    return Path.home() / ".claude" / "funny-programming-with-julia"


class StateManager:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else default_state_dir() / "state.db"
        self._ok = False
        self._open()

    # -- connection handling -------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.path), timeout=5)
        try:
            con.executescript(SCHEMA)
        except Exception:
            con.close()  # release the file handle (required on Windows before quarantine)
            raise
        return con

    def _open(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                self._connect().close()
            except sqlite3.DatabaseError:
                self._quarantine()
                self._connect().close()
            self._ok = True
        except Exception:
            self._ok = False

    def _quarantine(self) -> None:
        try:
            self.path.replace(self.path.with_suffix(f".corrupt-{int(time.time())}"))
        except OSError:
            try:
                self.path.unlink()
            except OSError:
                pass

    def _run(self, fn, default=None):
        if not self._ok:
            return default
        try:
            con = self._connect()
            try:
                with con:
                    return fn(con)
            finally:
                con.close()
        except sqlite3.DatabaseError as exc:
            if "locked" in str(exc).lower():
                return default
            self._quarantine()
            self._open()
            return default
        except Exception:
            return default

    # -- sessions ------------------------------------------------------------
    def touch_session(self, sid: str, now: float | None = None) -> float:
        """Register session (idempotent) and return its start time."""
        now = time.time() if now is None else now

        def f(con):
            con.execute("INSERT OR IGNORE INTO sessions VALUES (?,?,?)", (sid, now, now))
            con.execute("UPDATE sessions SET last_seen=? WHERE session_id=?", (now, sid))
            return con.execute("SELECT started_at FROM sessions WHERE session_id=?", (sid,)).fetchone()[0]

        return self._run(f, now)

    def reset_session(self, sid: str, now: float | None = None) -> None:
        """Fresh start for a session id (SessionStart with source startup)."""
        now = time.time() if now is None else now

        def f(con):
            for t in ("sessions", "fired", "events", "agents", "kv"):
                con.execute(f"DELETE FROM {t} WHERE session_id=?", (sid,))
            con.execute("INSERT INTO sessions VALUES (?,?,?)", (sid, now, now))

        self._run(f)

    def end_session(self, sid: str) -> None:
        def f(con):
            for t in ("sessions", "fired", "events", "agents", "kv"):
                con.execute(f"DELETE FROM {t} WHERE session_id=?", (sid,))

        self._run(f)

    def prune(self, max_age_days: float = 14, now: float | None = None) -> None:
        cutoff = (time.time() if now is None else now) - max_age_days * 86400

        def f(con):
            old = [r[0] for r in con.execute("SELECT session_id FROM sessions WHERE last_seen<?", (cutoff,))]
            for sid in old:
                for t in ("sessions", "fired", "events", "agents", "kv"):
                    con.execute(f"DELETE FROM {t} WHERE session_id=?", (sid,))

        self._run(f)

    # -- duplicate prevention ------------------------------------------------
    def try_fire(self, sid: str, rule: str, key: str = "", now: float | None = None,
                 cooldown: float = 0) -> bool:
        """Atomically claim (session, rule, key). True => caller may notify.

        With cooldown>0 an older claim for the same rule (any key) newer than
        `cooldown` seconds also blocks the notification.
        """
        now = time.time() if now is None else now

        def f(con):
            if cooldown > 0:
                last = con.execute("SELECT MAX(ts) FROM fired WHERE session_id=? AND rule=?",
                                   (sid, rule)).fetchone()[0]
                if last is not None and now - last < cooldown:
                    return False
            cur = con.execute("INSERT OR IGNORE INTO fired VALUES (?,?,?,?)", (sid, rule, key, now))
            return cur.rowcount == 1

        return bool(self._run(f, False))

    def has_fired(self, sid: str, rule: str, key: str = "") -> bool:
        return bool(self._run(lambda c: c.execute(
            "SELECT 1 FROM fired WHERE session_id=? AND rule=? AND key=?", (sid, rule, key)).fetchone(), False))

    def clear_fired(self, sid: str, rule: str) -> None:
        """Re-arm a rule (e.g. context dropped below threshold after compaction)."""
        self._run(lambda c: c.execute("DELETE FROM fired WHERE session_id=? AND rule=?", (sid, rule)))

    # -- generic events (skills, reviews, progress, ...) ---------------------
    def add_event(self, sid: str, kind: str, ref: str = "", now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._run(lambda c: c.execute("INSERT INTO events (session_id,kind,ref,ts) VALUES (?,?,?,?)",
                                      (sid, kind, ref, now)))

    def events(self, sid: str, kind: str, since: float = 0) -> list[tuple[str, float]]:
        return self._run(lambda c: [(r[0], r[1]) for r in c.execute(
            "SELECT ref, ts FROM events WHERE session_id=? AND kind=? AND ts>=? ORDER BY ts",
            (sid, kind, since))], [])

    def last_event_ts(self, sid: str, kind: str) -> float | None:
        return self._run(lambda c: c.execute(
            "SELECT MAX(ts) FROM events WHERE session_id=? AND kind=?", (sid, kind)).fetchone()[0], None)

    # -- agents --------------------------------------------------------------
    def agent_start(self, sid: str, agent_id: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._run(lambda c: c.execute("INSERT OR IGNORE INTO agents VALUES (?,?,?,NULL)", (sid, agent_id, now)))

    def agent_stop(self, sid: str, agent_id: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._run(lambda c: c.execute(
            "UPDATE agents SET stopped_at=? WHERE session_id=? AND agent_id=?", (now, sid, agent_id)))

    def active_agents(self, sid: str) -> list[tuple[str, float]]:
        return self._run(lambda c: [(r[0], r[1]) for r in c.execute(
            "SELECT agent_id, started_at FROM agents WHERE session_id=? AND stopped_at IS NULL", (sid,))], [])

    # -- key/value -----------------------------------------------------------
    def get(self, sid: str, k: str, default: str | None = None) -> str | None:
        row = self._run(lambda c: c.execute(
            "SELECT v FROM kv WHERE session_id=? AND k=?", (sid, k)).fetchone(), None)
        return row[0] if row else default

    def set(self, sid: str, k: str, v: str) -> None:
        self._run(lambda c: c.execute("INSERT OR REPLACE INTO kv VALUES (?,?,?)", (sid, k, str(v))))
