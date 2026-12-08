"""EnvironmentalKernel: append-only, hash-chained event stream + tiered, provenance-tracked anchors."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

GENESIS_HASH = "0" * 64
TIERS = (1, 2, 3)  # 1 = session/working, 2 = local registry, 3 = long-term anchors


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def resolve_db_path(db_path: Optional[str] = None) -> str:
    """Explicit path, else GATEKERNEL_DB env var. No silent relative default."""
    path = db_path or os.environ.get("GATEKERNEL_DB")
    if not path:
        raise ValueError("No database path: pass db_path or set GATEKERNEL_DB.")
    return path


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def event_hash(seq: int, ts: str, source: str, payload: str, prev_hash: str) -> str:
    return hashlib.sha256(f"{seq}|{ts}|{source}|{payload}|{prev_hash}".encode()).hexdigest()


SCHEMA = """
CREATE TABLE IF NOT EXISTS event_stream (
    seq INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    source TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS event_stream_no_update BEFORE UPDATE ON event_stream
BEGIN SELECT RAISE(ABORT, 'event_stream is append-only'); END;
CREATE TRIGGER IF NOT EXISTS event_stream_no_delete BEFORE DELETE ON event_stream
BEGIN SELECT RAISE(ABORT, 'event_stream is append-only'); END;

CREATE TABLE IF NOT EXISTS state_anchors (
    anchor_key TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    tier INTEGER NOT NULL CHECK (tier IN (1,2,3)),
    value TEXT NOT NULL,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS anchor_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anchor_key TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    source TEXT NOT NULL,
    changed_at TEXT NOT NULL
);
"""


class EnvironmentalKernel:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = resolve_db_path(db_path)
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        """Single connection factory: WAL, commit on success, rollback on error, always closed."""
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
        finally:
            conn.close()

    # ---------------- events ----------------
    def log_event(self, source: str, data: Any) -> int:
        payload = _canon(data)
        ts = utc_now()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT seq, hash FROM event_stream ORDER BY seq DESC LIMIT 1").fetchone()
                seq, prev = (row[0] + 1, row[1]) if row else (1, GENESIS_HASH)
                h = event_hash(seq, ts, source, payload, prev)
                conn.execute(
                    "INSERT INTO event_stream (seq, ts, source, payload, prev_hash, hash) VALUES (?,?,?,?,?,?)",
                    (seq, ts, source, payload, prev, h),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return seq

    def events(self, source: Optional[str] = None) -> list[dict[str, Any]]:
        q = "SELECT seq, ts, source, payload, prev_hash, hash FROM event_stream"
        args: tuple = ()
        if source:
            q += " WHERE source = ?"
            args = (source,)
        with self._conn() as conn:
            rows = conn.execute(q + " ORDER BY seq", args).fetchall()
        return [
            dict(seq=r[0], ts=r[1], source=r[2], data=json.loads(r[3]), prev_hash=r[4], hash=r[5])
            for r in rows
        ]

    def verify_chain(self) -> tuple[bool, list[str]]:
        """Recompute every hash; report gaps, broken links, and tampered rows."""
        problems: list[str] = []
        prev, expect = GENESIS_HASH, 1
        with self._conn() as conn:
            rows = conn.execute("SELECT seq, ts, source, payload, prev_hash, hash FROM event_stream ORDER BY seq").fetchall()
        for seq, ts, src, payload, prev_hash, h in rows:
            if seq != expect:
                problems.append(f"seq gap: expected {expect}, got {seq}")
            if prev_hash != prev:
                problems.append(f"seq {seq}: prev_hash does not link to previous event")
            if event_hash(seq, ts, src, payload, prev_hash) != h:
                problems.append(f"seq {seq}: hash mismatch (content altered)")
            prev, expect = h, seq + 1
        return (not problems, problems)

    # ---------------- anchors ----------------
    def set_anchor(self, key: str, category: str, value: Any, *, source: str, tier: int = 2) -> None:
        if not source or not str(source).strip():
            raise ValueError("set_anchor requires provenance (source).")
        if tier not in TIERS:
            raise ValueError(f"tier must be one of {TIERS}")
        new = _canon(value)
        now = utc_now()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT value FROM state_anchors WHERE anchor_key=?", (key,)).fetchone()
                old = row[0] if row else None
                conn.execute(
                    """INSERT INTO state_anchors (anchor_key, category, tier, value, source, updated_at)
                    VALUES (?,?,?,?,?,?) ON CONFLICT(anchor_key) DO UPDATE SET
                    category=excluded.category, tier=excluded.tier, value=excluded.value,
                    source=excluded.source, updated_at=excluded.updated_at""",
                    (key, category, tier, new, source, now),
                )
                conn.execute(
                    "INSERT INTO anchor_history (anchor_key, old_value, new_value, source, changed_at) VALUES (?,?,?,?,?)",
                    (key, old, new, source, now),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_anchor(self, key: str, default: Any = None) -> Any:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM state_anchors WHERE anchor_key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def list_anchors(self, tiers: Optional[list[int]] = None, categories: Optional[list[str]] = None) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT anchor_key, category, tier, value, source, updated_at FROM state_anchors "
                "ORDER BY tier, category, anchor_key"
            ).fetchall()
        cats = {c.lower() for c in categories} if categories else None
        out = []
        for k, c, t, v, s, u in rows:
            if tiers and t not in tiers:
                continue
            if cats and c.lower() not in cats:
                continue
            out.append(dict(key=k, category=c, tier=t, value=json.loads(v), source=s, updated_at=u))
        return out

    def anchor_history(self, key: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT old_value, new_value, source, changed_at FROM anchor_history "
                "WHERE anchor_key=? ORDER BY id",
                (key,),
            ).fetchall()
        return [
            dict(old=json.loads(o) if o else None, new=json.loads(n) if n else None, source=s, at=a)
            for o, n, s, a in rows
        ]

    def clear_tier(self, tier: int, *, source: str) -> int:
        """Remove anchors of one tier, recording each removal in anchor_history."""
        now = utc_now()
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT anchor_key, value FROM state_anchors WHERE tier=?", (tier,)).fetchall()
            for k, v in rows:
                conn.execute(
                    "INSERT INTO anchor_history (anchor_key, old_value, new_value, source, changed_at) VALUES (?,?,?,?,?)",
                    (k, v, None, source, now),
                )
            conn.execute("DELETE FROM state_anchors WHERE tier=?", (tier,))
            conn.execute("COMMIT")
        return len(rows)

    def export_context_snapshot(
        self,
        tiers: Optional[list[int]] = None,
        categories: Optional[list[str]] = None,
        budget_chars: Optional[int] = None,
    ) -> str:
        """Filtered, size-bounded injection payload. Lower tiers first; stops before exceeding budget."""
        header = "=== ACTIVE OPERATIONAL SNAPSHOT ==="
        lines = [header]
        used = len(header)
        dropped = 0
        for a in self.list_anchors(tiers, categories):
            line = f"[T{a['tier']}|{a['category'].upper()}] {a['key']}: {_canon(a['value'])}"
            if budget_chars is not None and used + 1 + len(line) > budget_chars:
                dropped += 1
                continue
            lines.append(line)
            used += 1 + len(line)
        if dropped:
            note = f"... ({dropped} anchors omitted for budget)"
            while budget_chars is not None and len(lines) > 1 and used + 1 + len(note) > budget_chars:
                used -= 1 + len(lines.pop())
                dropped += 1
                note = f"... ({dropped} anchors omitted for budget)"
            if budget_chars is None or used + 1 + len(note) <= budget_chars:
                lines.append(note)
        return "\n".join(lines)
