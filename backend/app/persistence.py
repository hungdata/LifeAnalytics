"""
Durable snapshot persistence for the in-memory `RescueTimeStateRepository`.

Why: free cloud hosts (Render Free, Koyeb, HF Spaces) restart / sleep the process, which
wipes RAM. When `DATABASE_URL` is set (Neon / Supabase / Render Postgres), this module:

- loads every finalized event + small state blob on startup,
- flushes only *changed* events and the state blob every `PERSIST_INTERVAL_SEC` seconds
  in a background thread (heartbeats arrive every 2s, so we never write per-request),
- flushes once more on graceful shutdown (SIGTERM when the host puts the app to sleep).

Without `DATABASE_URL` everything stays purely in-memory (local dev & tests unchanged).
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

logger = logging.getLogger("lifeanalytics.persistence")

# Small per-user state persisted as a single JSON blob (events are stored row-per-event).
STATE_FIELDS: tuple[str, ...] = (
    "open_sessions",
    "context_switches",
    "distraction_shifts",
    "comm_shifts",
    "focustime_by_user",
    "custom_blocked_apps",
    "custom_blocked_domains",
    "rule_overrides",
    "feedback",
    "goals",
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS la_events (
    idempotency_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    start_time TEXT NOT NULL,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS la_events_user_start_idx ON la_events (user_id, start_time);
CREATE TABLE IF NOT EXISTS la_state (
    state_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def _encode(obj: Any) -> Any:
    if isinstance(obj, datetime):
        return {"__dt__": obj.isoformat()}
    if isinstance(obj, (set, tuple)):
        return list(obj)
    raise TypeError(f"Not JSON serializable: {type(obj)!r}")


def _decode(obj: dict[str, Any]) -> Any:
    if len(obj) == 1 and "__dt__" in obj:
        return datetime.fromisoformat(obj["__dt__"])
    return obj


def dumps_state(state: dict[str, Any]) -> str:
    return json.dumps(state, default=_encode, ensure_ascii=False, sort_keys=True)


def loads_state(raw: str | dict[str, Any]) -> dict[str, Any]:
    text = raw if isinstance(raw, str) else json.dumps(raw)
    data = json.loads(text, object_hook=_decode)
    # `sig` is compared against a tuple in the heartbeat merger -> restore tuple type.
    for sess in (data.get("open_sessions") or {}).values():
        if isinstance(sess, dict) and isinstance(sess.get("sig"), list):
            sess["sig"] = tuple(sess["sig"])
    return data


def _event_fingerprint(ev: dict[str, Any]) -> tuple[Any, ...]:
    # Finalized events are immutable except for rule overrides (level/category).
    return (ev.get("productivity_level"), ev.get("category"), ev.get("duration_sec"))


def _shallow_copy_container(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in val.items()}
    if isinstance(val, list):
        return list(val)
    return val


def _snapshot_state_json(repo: Any) -> str:
    """Serialize `STATE_FIELDS` safely even while request threads update dicts concurrently."""
    for attempt in range(4):
        try:
            snapshot = {f: _shallow_copy_container(getattr(repo, f)) for f in STATE_FIELDS}
            return dumps_state(snapshot)
        except RuntimeError:
            if attempt == 3:
                raise
    raise RuntimeError("Failed to snapshot repository state")


class PostgresSnapshotStore:
    """Incremental snapshot writer for `RescueTimeStateRepository` backed by PostgreSQL."""

    def __init__(self, dsn: str, interval_sec: float = 10.0) -> None:
        self.dsn = dsn
        self.interval_sec = max(2.0, float(interval_sec))
        self._saved_events: dict[str, tuple[Any, ...]] = {}
        self._saved_state_json: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ connection
    @contextmanager
    def _connect(self) -> Iterator[Any]:
        """Open a short-lived connection, commit on success, rollback on error, always close."""
        import psycopg2

        conn = psycopg2.connect(self.dsn, connect_timeout=10)
        try:
            with conn:  # transaction scope (commit / rollback)
                yield conn
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)

    # ------------------------------------------------------------------ load
    def load_into(self, repo: Any) -> int:
        self.ensure_schema()
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT idempotency_key, payload FROM la_events")
            rows = cur.fetchall()
            cur.execute("SELECT payload FROM la_state WHERE state_key = 'repo'")
            state_row = cur.fetchone()

        for key, payload in rows:
            ev = payload if isinstance(payload, dict) else json.loads(payload)
            repo.events_by_key[key] = ev
            self._saved_events[key] = _event_fingerprint(ev)

        if state_row:
            state = loads_state(state_row[0])
            for field in STATE_FIELDS:
                if field in state:
                    setattr(repo, field, state[field])
            self._saved_state_json = _snapshot_state_json(repo)

        logger.info("Loaded %d events from PostgreSQL", len(rows))
        return len(rows)

    # ------------------------------------------------------------------ save
    def flush(self, repo: Any) -> dict[str, int]:
        from psycopg2.extras import Json, execute_values

        with self._lock:
            # list(dict.items()) is atomic under the GIL -> safe vs concurrent request threads
            current = list(repo.events_by_key.items())
            current_keys = {k for k, _ in current}
            upserts = [
                (k, ev.get("user_id", ""), ev.get("start_time", ""), Json(ev))
                for k, ev in current
                if self._saved_events.get(k) != _event_fingerprint(ev)
            ]
            deletes = [k for k in self._saved_events if k not in current_keys]
            state_json = _snapshot_state_json(repo)
            state_changed = state_json != self._saved_state_json

            if not upserts and not deletes and not state_changed:
                return {"upserted": 0, "deleted": 0, "state": 0}

            with self._connect() as conn, conn.cursor() as cur:
                if upserts:
                    execute_values(
                        cur,
                        "INSERT INTO la_events (idempotency_key, user_id, start_time, payload) VALUES %s "
                        "ON CONFLICT (idempotency_key) DO UPDATE SET payload = EXCLUDED.payload, "
                        "updated_at = NOW()",
                        upserts,
                    )
                if deletes:
                    cur.execute("DELETE FROM la_events WHERE idempotency_key = ANY(%s)", (deletes,))
                if state_changed:
                    cur.execute(
                        "INSERT INTO la_state (state_key, payload) VALUES ('repo', %s::jsonb) "
                        "ON CONFLICT (state_key) DO UPDATE SET payload = EXCLUDED.payload, updated_at = NOW()",
                        (state_json,),
                    )

            for k, ev in current:
                self._saved_events[k] = _event_fingerprint(ev)
            for k in deletes:
                self._saved_events.pop(k, None)
            self._saved_state_json = state_json
            return {"upserted": len(upserts), "deleted": len(deletes), "state": int(state_changed)}

    # ------------------------------------------------------------------ background loop
    def start(self, repo: Any) -> None:
        if self._thread and self._thread.is_alive():
            return

        def _loop() -> None:
            while not self._stop.wait(self.interval_sec):
                try:
                    self.flush(repo)
                except Exception:  # noqa: BLE001 - never crash the API because DB blipped
                    logger.exception("Snapshot flush failed (will retry)")

        self._stop.clear()
        self._thread = threading.Thread(target=_loop, name="la-persist", daemon=True)
        self._thread.start()

    def stop(self, repo: Any) -> None:
        self._stop.set()
        try:
            self.flush(repo)
        except Exception:  # noqa: BLE001
            logger.exception("Final snapshot flush failed")


def build_store_from_env() -> PostgresSnapshotStore | None:
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn or os.getenv("LIFE_DISABLE_PERSISTENCE", "").strip() == "1":
        return None
    if dsn.startswith("postgres://"):
        dsn = "postgresql://" + dsn[len("postgres://"):]
    return PostgresSnapshotStore(dsn, interval_sec=float(os.getenv("PERSIST_INTERVAL_SEC", "10")))
