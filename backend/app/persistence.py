"""
Per-user PostgreSQL persistence layer for LifeAnalytics on Neon Lakebase Postgres.

Design aligned with Neon & multi-user SaaS best practices:
- Loads `.env.local` then `.env` for local runs without overriding explicit process env vars.
- Uses pooled `DATABASE_URL` (`-pooler`) for runtime per-user queries & delta writes.
- Uses direct `DATABASE_URL_UNPOOLED` (non-pooled) for DDL / schema migrations (`ensure_schema`,
  `apply_sql_schema`).
- Strictly isolates all state and events by `user_id` (`la_users`, `la_device_tokens`,
  `la_user_state`, `la_events`) with bounded date-range queries (zero global all-user RAM load).
- Zero DB queries when idle so Neon compute cleanly scales to zero.
"""

from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("lifeanalytics.persistence")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORE_SCHEMA_PATH = REPO_ROOT / "backend" / "sql" / "schema.sql"

# Fields stored inside `la_user_state.payload` for ONE isolated `user_id`.
USER_STATE_FIELDS: tuple[str, ...] = (
    "open_session",
    "focustime",
    "context_switches",
    "distraction_shifts",
    "comm_shifts",
    "shifts_date",
    "custom_blocked_apps",
    "custom_blocked_domains",
    "unblocked_defaults",
    "rule_overrides",
    "feedback",
    "goals",
    "ai_quota",
)

# Kept exported for compatibility with existing tests/utilities.
STATE_FIELDS: tuple[str, ...] = (
    "open_sessions",
    "context_switches",
    "distraction_shifts",
    "comm_shifts",
    "focustime_by_user",
    "custom_blocked_apps",
    "custom_blocked_domains",
    "unblocked_defaults",
    "rule_overrides",
    "feedback",
    "goals",
)

SCHEMA_SQL = (
    DEFAULT_CORE_SCHEMA_PATH.read_text(encoding="utf-8")
    if DEFAULT_CORE_SCHEMA_PATH.is_file()
    else """
CREATE TABLE IF NOT EXISTS la_users (
    user_id TEXT PRIMARY KEY,
    email_hash TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS la_device_tokens (
    token_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES la_users(user_id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    token_prefix TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT 'macOS / Windows / Browser',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS la_device_tokens_user_idx ON la_device_tokens (user_id);
CREATE TABLE IF NOT EXISTS la_user_state (
    user_id TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS la_events (
    idempotency_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    start_time TEXT NOT NULL,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS la_events_user_start_idx ON la_events (user_id, start_time);
CREATE TABLE IF NOT EXISTS la_pair_sessions (
    pair_code TEXT PRIMARY KEY,
    claim_challenge TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT 'LifeAnalytics Device',
    user_id TEXT NOT NULL DEFAULT '',
    wrapped_token TEXT NOT NULL DEFAULT '',
    user_email TEXT NOT NULL DEFAULT '',
    user_display_name TEXT NOT NULL DEFAULT '',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    approved_at TIMESTAMPTZ,
    claimed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS la_pair_sessions_exp_idx ON la_pair_sessions (expires_at);
CREATE TABLE IF NOT EXISTS la_state (
    state_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""
)


def _strip_wrapping_quotes(val: str) -> str:
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        return val[1:-1]
    return val


def load_local_env_files(repo_root: Path | None = None) -> list[str]:
    """
    Load `.env.local` then `.env` into `os.environ` without overwriting existing non-empty vars.
    """
    root = repo_root or REPO_ROOT
    loaded: list[str] = []
    for filename in (".env.local", ".env"):
        path = root / filename
        if not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for raw_line in lines:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].lstrip()
            key, val = line.split("=", 1)
            key = key.strip()
            val = _strip_wrapping_quotes(val.strip())
            if key and not os.getenv(key):
                os.environ[key] = val
        loaded.append(filename)
    return loaded


def _normalize_pg_dsn(raw: str) -> str:
    dsn = _strip_wrapping_quotes(raw.strip())
    if dsn.startswith("postgres://"):
        return "postgresql://" + dsn[len("postgres://"):]
    return dsn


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
    for sess in (data.get("open_sessions") or {}).values():
        if isinstance(sess, dict) and isinstance(sess.get("sig"), list):
            sess["sig"] = tuple(sess["sig"])
    if isinstance(data.get("open_session"), dict) and isinstance(data["open_session"].get("sig"), list):
        data["open_session"]["sig"] = tuple(data["open_session"]["sig"])
    return data


def _event_fingerprint(ev: dict[str, Any]) -> tuple[str, tuple[Any, ...]]:
    return (
        str(ev.get("user_id", "")),
        (ev.get("productivity_level"), ev.get("category"), ev.get("duration_sec")),
    )


def _shallow_copy_container(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in val.items()}
    if isinstance(val, list):
        return list(val)
    return val


def _snapshot_state_json(repo: Any) -> str:
    for attempt in range(4):
        try:
            snapshot = {f: _shallow_copy_container(getattr(repo, f)) for f in STATE_FIELDS}
            return dumps_state(snapshot)
        except RuntimeError:
            if attempt == 3:
                raise
    raise RuntimeError("Failed to snapshot repository state")


class PostgresUserStore:
    """
    Isolated per-user PostgreSQL persistence store for Neon Lakebase Postgres.

    - Schema DDL runs over `unpooled_dsn` (`DATABASE_URL_UNPOOLED`).
    - Runtime per-user reads/writes run over pooled `dsn` (`DATABASE_URL`).
    - All mutations/queries are strictly scoped by `user_id`.
    """

    def __init__(self, dsn: str, unpooled_dsn: str | None = None, interval_sec: float = 10.0) -> None:
        self.dsn = _normalize_pg_dsn(dsn)
        clean_unpooled = _normalize_pg_dsn(unpooled_dsn) if unpooled_dsn else ""
        self.unpooled_dsn = clean_unpooled or self.dsn
        self.interval_sec = max(2.0, float(interval_sec))
        self._schema_ready = False
        self._schema_lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._saved_user_states: dict[str, str] = {}
        self._saved_events: dict[str, tuple[str, tuple[Any, ...]]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def has_separate_unpooled(self) -> bool:
        return bool(self.unpooled_dsn and self.unpooled_dsn != self.dsn)

    @contextmanager
    def _connect(self, *, direct: bool = False) -> Iterator[Any]:
        import psycopg2

        target_dsn = self.unpooled_dsn if direct else self.dsn
        conn = psycopg2.connect(target_dsn, connect_timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self._schema_lock:
            if self._schema_ready:
                return
            with self._connect(direct=True) as conn, conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)
            self._schema_ready = True

    def apply_sql_schema(self, schema_path: Path | None = None) -> None:
        self._schema_ready = False
        self.ensure_schema()
        path = schema_path or DEFAULT_CORE_SCHEMA_PATH
        if path.is_file():
            sql_text = path.read_text(encoding="utf-8")
            with self._connect(direct=True) as conn, conn.cursor() as cur:
                cur.execute(sql_text)

    # ------------------------------------------------------------------ users & device tokens
    def upsert_user(
        self,
        *,
        user_id: str,
        email_hash: str = "",
        email: str = "",
        display_name: str = "",
        avatar_url: str = "",
        timezone_name: str = "Asia/Ho_Chi_Minh",
    ) -> dict[str, Any]:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO la_users (user_id, email_hash, email, display_name, avatar_url, timezone, last_seen_at)
                VALUES (%s, %s, %s, %s, %s, %s, NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                    email_hash = CASE WHEN EXCLUDED.email_hash <> '' THEN EXCLUDED.email_hash ELSE la_users.email_hash END,
                    email = CASE WHEN EXCLUDED.email <> '' THEN EXCLUDED.email ELSE la_users.email END,
                    display_name = CASE WHEN EXCLUDED.display_name <> '' THEN EXCLUDED.display_name ELSE la_users.display_name END,
                    avatar_url = CASE WHEN EXCLUDED.avatar_url <> '' THEN EXCLUDED.avatar_url ELSE la_users.avatar_url END,
                    last_seen_at = NOW()
                RETURNING user_id, email, display_name, avatar_url, timezone
                """,
                (user_id, email_hash, email, display_name, avatar_url, timezone_name),
            )
            row = cur.fetchone()
        return {
            "user_id": row[0],
            "email": row[1],
            "display_name": row[2],
            "avatar_url": row[3],
            "timezone": row[4],
        }

    def get_user(self, user_id: str) -> dict[str, Any] | None:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, email, display_name, avatar_url, timezone FROM la_users WHERE user_id = %s",
                (user_id,),
            )
            row = cur.fetchone()
        if not row:
            return None
        return {
            "user_id": row[0],
            "email": row[1],
            "display_name": row[2],
            "avatar_url": row[3],
            "timezone": row[4],
        }

    def create_device_token(
        self,
        *,
        token_id: str,
        user_id: str,
        token_hash: str,
        token_prefix: str,
        device_name: str,
    ) -> dict[str, Any]:
        self.ensure_schema()
        self.upsert_user(user_id=user_id)
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO la_device_tokens (token_id, user_id, token_hash, token_prefix, device_name)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING token_id, user_id, token_prefix, device_name, created_at
                """,
                (token_id, user_id, token_hash, token_prefix, device_name),
            )
            row = cur.fetchone()
        return {
            "token_id": row[0],
            "user_id": row[1],
            "token_prefix": row[2],
            "device_name": row[3],
            "created_at": row[4].isoformat() if hasattr(row[4], "isoformat") else str(row[4]),
        }

    def list_device_tokens(self, user_id: str) -> list[dict[str, Any]]:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT token_id, token_prefix, device_name, created_at, last_used_at
                FROM la_device_tokens
                WHERE user_id = %s AND revoked_at IS NULL
                ORDER BY created_at DESC
                LIMIT 50
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        return [
            {
                "token_id": r[0],
                "token_prefix": r[1],
                "device_name": r[2],
                "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else str(r[3]),
                "last_used_at": r[4].isoformat() if r[4] and hasattr(r[4], "isoformat") else None,
            }
            for r in rows
        ]

    def revoke_device_token(self, *, user_id: str, token_id: str) -> bool:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE la_device_tokens
                SET revoked_at = NOW()
                WHERE token_id = %s AND user_id = %s AND revoked_at IS NULL
                """,
                (token_id, user_id),
            )
            return cur.rowcount > 0

    def resolve_device_token(self, token_hash: str) -> dict[str, Any] | None:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.token_id, t.user_id, t.device_name, u.email, u.display_name
                FROM la_device_tokens t
                JOIN la_users u ON u.user_id = t.user_id
                WHERE t.token_hash = %s AND t.revoked_at IS NULL
                """,
                (token_hash,),
            )
            row = cur.fetchone()
            if row:
                cur.execute(
                    "UPDATE la_device_tokens SET last_used_at = NOW() WHERE token_id = %s",
                    (row[0],),
                )
        if not row:
            return None
        return {
            "token_id": row[0],
            "user_id": row[1],
            "device_name": row[2],
            "email": row[3],
            "display_name": row[4],
        }

    # ------------------------------------------------------------------ PKCE device pair sessions
    def init_pair_session(
        self,
        *,
        pair_code: str,
        claim_challenge: str,
        device_name: str,
        expires_at_iso: str,
    ) -> None:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM la_pair_sessions WHERE expires_at < NOW() - INTERVAL '24 hours'")
            cur.execute(
                """
                INSERT INTO la_pair_sessions (pair_code, claim_challenge, device_name, expires_at)
                VALUES (%s, %s, %s, %s::timestamptz)
                ON CONFLICT (pair_code) DO NOTHING
                """,
                (pair_code, claim_challenge, device_name, expires_at_iso),
            )

    def approve_pair_session(
        self,
        *,
        pair_code: str,
        claim_challenge: str,
        user_id: str,
        wrapped_token: str,
        device_name: str,
        user_email: str,
        user_display_name: str,
        expires_at_iso: str,
    ) -> dict[str, Any]:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT claim_challenge, claimed_at, (expires_at <= NOW()), device_name
                FROM la_pair_sessions
                WHERE pair_code = %s
                FOR UPDATE
                """,
                (pair_code,),
            )
            row = cur.fetchone()
            if row:
                existing_ch, claimed_at, is_expired, existing_dev = row
                if claimed_at is not None:
                    raise ValueError("already_claimed")
                if is_expired:
                    raise ValueError("expired")
                if claim_challenge and existing_ch and not hmac.compare_digest(existing_ch, claim_challenge):
                    raise ValueError("challenge_mismatch")
                effective_dev = (device_name or "").strip() or existing_dev or "LifeAnalytics Device"
                cur.execute(
                    """
                    UPDATE la_pair_sessions
                    SET user_id = %s,
                        wrapped_token = %s,
                        device_name = %s,
                        user_email = %s,
                        user_display_name = %s,
                        approved_at = NOW(),
                        expires_at = %s::timestamptz
                    WHERE pair_code = %s
                    """,
                    (user_id, wrapped_token, effective_dev, user_email, user_display_name, expires_at_iso, pair_code),
                )
            else:
                if not claim_challenge:
                    raise ValueError("missing_challenge")
                effective_dev = (device_name or "").strip() or "LifeAnalytics Device"
                cur.execute(
                    """
                    INSERT INTO la_pair_sessions (
                        pair_code, claim_challenge, device_name, user_id, wrapped_token,
                        user_email, user_display_name, expires_at, approved_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s::timestamptz, NOW())
                    """,
                    (
                        pair_code,
                        claim_challenge,
                        effective_dev,
                        user_id,
                        wrapped_token,
                        user_email,
                        user_display_name,
                        expires_at_iso,
                    ),
                )
        return {"pair_code": pair_code, "device_name": effective_dev, "status": "approved"}

    def claim_pair_session(self, *, pair_code: str, claim_challenge: str) -> dict[str, Any]:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT claim_challenge, device_name, user_id, wrapped_token, user_email,
                       user_display_name, failed_attempts, (expires_at <= NOW()), approved_at, claimed_at
                FROM la_pair_sessions
                WHERE pair_code = %s
                FOR UPDATE
                """,
                (pair_code,),
            )
            row = cur.fetchone()
            if not row:
                return {"status": "pending"}
            (
                row_ch,
                dev_name,
                uid,
                wrapped_token,
                user_email,
                user_display_name,
                failed_attempts,
                is_expired,
                approved_at,
                claimed_at,
            ) = row
            if claimed_at is not None:
                return {"status": "claimed"}
            if is_expired:
                return {"status": "expired"}
            if approved_at is None or not wrapped_token:
                return {"status": "pending"}
            if int(failed_attempts or 0) >= 5:
                return {"status": "locked"}
            if not hmac.compare_digest(str(row_ch), claim_challenge):
                cur.execute(
                    "UPDATE la_pair_sessions SET failed_attempts = failed_attempts + 1 WHERE pair_code = %s",
                    (pair_code,),
                )
                return {"status": "invalid_verifier"}
            cur.execute(
                "UPDATE la_pair_sessions SET claimed_at = NOW(), wrapped_token = '' WHERE pair_code = %s",
                (pair_code,),
            )
            return {
                "status": "approved",
                "wrapped_token": wrapped_token,
                "user_id": uid,
                "email": user_email,
                "display_name": user_display_name,
                "device_name": dev_name,
            }

    # ------------------------------------------------------------------ per-user state & events
    def load_user(self, repo: Any, user_id: str, *, since_iso: str) -> int:
        """Load ONLY one `user_id`'s state row and recent/today events into `repo`."""
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute("SELECT payload FROM la_user_state WHERE user_id = %s", (user_id,))
            state_row = cur.fetchone()
            cur.execute(
                "SELECT idempotency_key, payload FROM la_events WHERE user_id = %s AND start_time >= %s",
                (user_id, since_iso),
            )
            event_rows = cur.fetchall()

        loaded_state: dict[str, Any] = {}
        if state_row:
            loaded_state = loads_state(state_row[0])
        elif user_id == "local_user":
            # One-time seamless migration from legacy single-row `la_state ('repo')` if present.
            loaded_state = self._load_legacy_local_user_state()

        repo.apply_user_state_dict(user_id, loaded_state)
        self._saved_user_states[user_id] = dumps_state(repo.export_user_state_dict(user_id))

        for key, payload in event_rows:
            ev = payload if isinstance(payload, dict) else json.loads(payload)
            repo.events_by_key[key] = ev
            self._saved_events[key] = _event_fingerprint(ev)

        repo.loaded_users.add(user_id)
        return len(event_rows)

    def _load_legacy_local_user_state(self) -> dict[str, Any]:
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute("SELECT payload FROM la_state WHERE state_key = 'repo'")
            row = cur.fetchone()
        if not row:
            return {}
        legacy = loads_state(row[0])
        uid = "local_user"
        return {
            "open_session": (legacy.get("open_sessions") or {}).get(uid),
            "focustime": (legacy.get("focustime_by_user") or {}).get(uid),
            "context_switches": (legacy.get("context_switches") or {}).get(uid, 0),
            "distraction_shifts": (legacy.get("distraction_shifts") or {}).get(uid, 0),
            "comm_shifts": (legacy.get("comm_shifts") or {}).get(uid, 0),
            "custom_blocked_apps": (legacy.get("custom_blocked_apps") or {}).get(uid, []),
            "custom_blocked_domains": (legacy.get("custom_blocked_domains") or {}).get(uid, []),
            "rule_overrides": (legacy.get("rule_overrides") or {}).get(uid, {}),
            "goals": [g for g in (legacy.get("goals") or []) if g.get("user_id") == uid],
            "feedback": [f for f in (legacy.get("feedback") or []) if f.get("user_id") == uid],
        }

    def fetch_user_events(
        self,
        user_id: str,
        *,
        start_iso: str | None = None,
        end_iso: str | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        """Query events strictly for one `user_id` with bounded date range / limit."""
        self.ensure_schema()
        clauses = ["user_id = %s"]
        params: list[Any] = [user_id]
        if start_iso:
            clauses.append("start_time >= %s")
            params.append(start_iso)
        if end_iso:
            clauses.append("start_time < %s")
            params.append(end_iso)
        params.append(max(1, min(limit, 20000)))
        sql = (
            "SELECT payload FROM la_events "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY start_time ASC LIMIT %s"
        )
        with self._connect(direct=False) as conn, conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
        return [r[0] if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]

    def flush_user(self, repo: Any, user_id: str) -> dict[str, int]:
        """Persist dirty events and `la_user_state` row for ONE `user_id`."""
        from psycopg2.extras import Json, execute_values

        self.ensure_schema()
        with self._flush_lock:
            current_events = [
                (k, ev)
                for k, ev in list(repo.events_by_key.items())
                if ev.get("user_id") == user_id
            ]
            upserts = [
                (k, user_id, ev.get("start_time", ""), Json(ev))
                for k, ev in current_events
                if self._saved_events.get(k) != _event_fingerprint(ev)
            ]
            state_json = dumps_state(repo.export_user_state_dict(user_id))
            state_changed = state_json != self._saved_user_states.get(user_id)

            if not upserts and not state_changed:
                return {"upserted": 0, "state": 0}

            with self._connect(direct=False) as conn, conn.cursor() as cur:
                if upserts:
                    execute_values(
                        cur,
                        "INSERT INTO la_events (idempotency_key, user_id, start_time, payload) VALUES %s "
                        "ON CONFLICT (idempotency_key) DO UPDATE SET payload = EXCLUDED.payload, "
                        "updated_at = NOW()",
                        upserts,
                    )
                if state_changed:
                    cur.execute(
                        "INSERT INTO la_user_state (user_id, payload) VALUES (%s, %s::jsonb) "
                        "ON CONFLICT (user_id) DO UPDATE SET payload = EXCLUDED.payload, updated_at = NOW()",
                        (user_id, state_json),
                    )

            for k, ev in current_events:
                self._saved_events[k] = _event_fingerprint(ev)
            self._saved_user_states[user_id] = state_json
            return {"upserted": len(upserts), "state": int(state_changed)}

    def flush_all_loaded(self, repo: Any) -> dict[str, int]:
        total_upserted = 0
        total_states = 0
        for uid in list(repo.loaded_users):
            res = self.flush_user(repo, uid)
            total_upserted += res["upserted"]
            total_states += res["state"]
        return {"upserted": total_upserted, "states": total_states}

    def erase_user(self, user_id: str) -> int:
        self.ensure_schema()
        with self._flush_lock:
            with self._connect(direct=False) as conn, conn.cursor() as cur:
                cur.execute("DELETE FROM la_events WHERE user_id = %s", (user_id,))
                deleted_events = cur.rowcount
                cur.execute("DELETE FROM la_user_state WHERE user_id = %s", (user_id,))
                cur.execute("DELETE FROM la_device_tokens WHERE user_id = %s", (user_id,))
            self._saved_user_states.pop(user_id, None)
            for k in [key for key, (uid, _fp) in self._saved_events.items() if uid == user_id]:
                self._saved_events.pop(k, None)
            return int(deleted_events)

    # ------------------------------------------------------------------ background loop
    def start(self, repo: Any) -> None:
        if self._thread and self._thread.is_alive():
            return

        def _loop() -> None:
            while not self._stop.wait(self.interval_sec):
                try:
                    self.flush_all_loaded(repo)
                except Exception:  # noqa: BLE001
                    logger.exception("Per-user snapshot flush failed (will retry)")

        self._stop.clear()
        self._thread = threading.Thread(target=_loop, name="la-persist", daemon=True)
        self._thread.start()

    def stop(self, repo: Any) -> None:
        self._stop.set()
        try:
            self.flush_all_loaded(repo)
        except Exception:  # noqa: BLE001
            logger.exception("Final snapshot flush failed")


class PostgresSnapshotStore(PostgresUserStore):
    """Backwards-compatible alias extending `PostgresUserStore` with bulk `load_into`/`flush`."""

    def load_into(self, repo: Any) -> int:
        self.ensure_schema()
        with self._connect(direct=False) as conn, conn.cursor() as cur:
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
            self._saved_user_states["__legacy__"] = _snapshot_state_json(repo)

        return len(rows)

    def flush(self, repo: Any) -> dict[str, int]:
        from psycopg2.extras import Json, execute_values

        with self._flush_lock:
            current = list(repo.events_by_key.items())
            current_keys = {k for k, _ in current}
            upserts = [
                (k, ev.get("user_id", ""), ev.get("start_time", ""), Json(ev))
                for k, ev in current
                if self._saved_events.get(k) != _event_fingerprint(ev)
            ]
            deletes = [k for k in self._saved_events if k not in current_keys]
            state_json = _snapshot_state_json(repo)
            state_changed = state_json != self._saved_user_states.get("__legacy__")

            if not upserts and not deletes and not state_changed:
                return {"upserted": 0, "deleted": 0, "state": 0}

            with self._connect(direct=False) as conn, conn.cursor() as cur:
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
            self._saved_user_states["__legacy__"] = state_json
            return {"upserted": len(upserts), "deleted": len(deletes), "state": int(state_changed)}


def build_store_from_env() -> PostgresSnapshotStore | None:
    if os.getenv("LIFE_DISABLE_PERSISTENCE", "").strip() == "1":
        return None
    pooled = os.getenv("DATABASE_URL", "").strip()
    unpooled = os.getenv("DATABASE_URL_UNPOOLED", "").strip()
    dsn = pooled or unpooled
    if not dsn:
        return None
    return PostgresSnapshotStore(
        dsn=dsn,
        unpooled_dsn=unpooled or dsn,
        interval_sec=float(os.getenv("PERSIST_INTERVAL_SEC", "10")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="LifeAnalytics Neon/PostgreSQL Persistence & Schema Helper")
    parser.add_argument("--migrate", action="store_true", help="Apply multi-user & core SQL schemas via direct DSN")
    args = parser.parse_args()
    load_local_env_files()
    store = build_store_from_env()
    if store is None:
        raise SystemExit("DATABASE_URL is not configured (or persistence disabled).")
    if args.migrate:
        store.apply_sql_schema()
        print("Applied multi-user snapshot and core SQL schemas successfully.")
