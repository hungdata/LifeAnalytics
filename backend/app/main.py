"""
FastAPI Service for LifeAnalytics RescueTime AI System (v5.0 — Multi-User Google + Neon Edition).

Provides:
- Multi-user authentication: trusted BFF `X-API-Key`, scoped per-user session tokens
  (`Bearer la_sess_...`), and revocable per-user Device Tokens (`Bearer la_dev_...`)
- Strict per-user isolation across Neon Postgres (`la_users`, `la_device_tokens`, `la_user_state`,
  `la_events`) with bounded RAM cache and 4 independent per-user daily OpenAI quota buckets
  (`live_nudge`, `heartbeat_classify`, `insights`, `youtube_classify`)
- `POST /api/v1/live/heartbeat`: Real-time Continuous Interval Merger (zero 300s lag)
- `GET  /api/v1/live/status`: Live Now banner, Productivity Pulse (0–100), 5-level breakdown,
  Daily Review metrics, Top Apps/Sites, FocusTime state & OpenAI quota
- `POST /api/v1/focustime/start|stop|record-block|blocklist` & `POST /api/v1/rules/override`
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from backend.app.auth import (
    AuthContext,
    derive_google_user_id,
    device_token_cache,
    generate_device_token,
    hash_token,
    is_cloud_auth_enforced,
    issue_session_token,
    resolve_effective_user_id,
    unwrap_pair_secret,
    verify_session_token,
    wrap_pair_secret,
)
from backend.app.persistence import build_store_from_env, load_local_env_files
from backend.app.privacy import is_excluded_web_source, sanitize_text, sanitize_url
from backend.app.schemas import (
    AIInsightsRequest,
    AuthSessionExchangeRequest,
    BatchEventIngestRequest,
    BatchEventIngestResponse,
    DesktopPermissionTriggerRequest,
    DeviceTokenCreateRequest,
    EraseUserDataRequest,
    FeedbackRequest,
    FocusTimeBlocklistAddRequest,
    FocusTimeBlocklistRemoveRequest,
    FocusTimeRecordBlockRequest,
    FocusTimeSnoozeRequest,
    FocusTimeStartRequest,
    FocusTimeStopRequest,
    LiveHeartbeatRequest,
    MacOSPermissionTriggerRequest,
    PairSessionApproveRequest,
    PairSessionClaimRequest,
    PairSessionInitRequest,
    RefreshLiveSuggestionRequest,
    RuleOverrideRemoveRequest,
    RuleOverrideRequest,
    UserGoalRequest,
    YouTubeClassifyRequest,
)
from ml_engine.analytics.behavioral_analytics import (
    aggregate_hourly_buckets_for_date,
    build_multiday_trend,
    compute_adaptive_goal_pace,
    compute_real_avg_session_min,
    extract_context_transitions,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    DEFAULT_BLOCKED_APPS,
    DEFAULT_BLOCKED_DOMAINS,
    LEVEL_LABELS,
    YOUTUBE_MIXED_DOMAINS,
    OpenAIStudyCoach,
    classify_rescuetime_activity,
    parse_youtube_link,
)
from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse
from web_workspace.focus_room import build_deepwork_portal_html

# Load `.env.local` (Neon `neon env pull`) then `.env` when running outside pytest.
if "pytest" not in sys.modules:
    load_local_env_files()

DEFAULT_TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh"))

COMM_DOMAINS: tuple[str, ...] = (
    "messenger.com",
    "chat.zalo.me",
    "zalo.me",
    "web.telegram.org",
    "telegram.org",
    "discord.com",
    "web.whatsapp.com",
    "whatsapp.com",
    "teams.microsoft.com",
    "app.slack.com",
    "slack.com",
)

COMM_MARKERS = (
    "zalo",
    "telegram",
    "messenger",
    "discord",
    "slack",
    "teams",
    "ms-teams",
    "outlook",
    "whatsapp",
    "mail",
    "gmail",
    "zoom",
    "messages",
)

_MAX_CACHED_USERS = 200
logger = logging.getLogger("lifeanalytics.backend")

# Optional Postgres store (enabled when DATABASE_URL is set, e.g. Neon on Render).
persistence_store = build_store_from_env()


AI_QUOTA_BUCKETS: tuple[str, ...] = (
    "live_nudge",
    "heartbeat_classify",
    "insights",
    "youtube_classify",
)

# Maps bucket -> (primary_env_var, default_limit, legacy_fallback_env_var)
_AI_QUOTA_ENV_CONFIG: dict[str, tuple[str, int, str | None]] = {
    "live_nudge": ("OPENAI_DAILY_LIMIT_LIVE_NUDGE", 40, "OPENAI_DAILY_LIMIT_PER_USER"),
    "heartbeat_classify": ("OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY", 100, None),
    "insights": ("OPENAI_DAILY_LIMIT_INSIGHTS", 100, None),
    "youtube_classify": ("OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY", 100, None),
}


def _validate_quota_feature(feature: str) -> str:
    if feature not in _AI_QUOTA_ENV_CONFIG:
        raise ValueError(f"Unknown AI quota feature: {feature!r}")
    return feature


def _openai_daily_limit(feature: str = "live_nudge") -> int:
    feat = _validate_quota_feature(feature)
    env_name, default_limit, legacy_env = _AI_QUOTA_ENV_CONFIG[feat]
    raw = os.getenv(env_name, "").strip()
    if not raw and legacy_env:
        raw = os.getenv(legacy_env, "").strip()
    if not raw:
        return default_limit
    try:
        return max(0, int(raw))
    except ValueError:
        return default_limit


class RescueTimeStateRepository:
    """Thread-safe, per-user isolated state repository backed optionally by Neon Postgres."""

    def __init__(self) -> None:
        self.events_by_key: dict[str, dict[str, Any]] = {}
        self.open_sessions: dict[str, dict[str, Any]] = {}
        self.last_heartbeat_meta: dict[str, dict[str, Any]] = {}
        self.context_switches: dict[str, int] = {}
        self.distraction_shifts: dict[str, int] = {}
        self.comm_shifts: dict[str, int] = {}
        self.shifts_date: dict[str, str] = {}
        self.focustime_by_user: dict[str, dict[str, Any]] = {}
        self.custom_blocked_apps: dict[str, list[str]] = {}
        self.custom_blocked_domains: dict[str, list[str]] = {}
        self.unblocked_defaults: dict[str, list[str]] = {}
        self.snoozed_targets: dict[str, dict[str, datetime]] = {}
        self.rule_overrides: dict[str, dict[str, dict[str, Any]]] = {}
        self.permissions_by_user: dict[str, dict[str, Any]] = {}
        self.pending_permission_prompt: dict[str, bool] = {}
        self.pending_permission_pane: dict[str, str] = {}
        self.live_ai_suggestions: dict[str, dict[str, Any]] = {}
        self.ai_quota_by_user: dict[str, dict[str, Any]] = {}
        self.ai_in_flight: set[str] = set()
        self.ai_lock = threading.Lock()
        self.feedback: list[dict[str, Any]] = []
        self.goals: list[dict[str, Any]] = []
        # Multi-user directory & in-memory token store (used when Postgres is disabled)
        self.users_by_id: dict[str, dict[str, Any]] = {}
        self.device_tokens_by_hash: dict[str, dict[str, Any]] = {}
        self.pair_sessions: dict[str, dict[str, Any]] = {}
        self._pair_rate_window: dict[str, list[float]] = {}
        self.loaded_users: set[str] = set()
        self._user_last_access: dict[str, float] = {}
        self._user_locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()

    def lock_for_user(self, user_id: str) -> threading.RLock:
        with self._locks_guard:
            lk = self._user_locks.get(user_id)
            if lk is None:
                lk = threading.RLock()
                self._user_locks[user_id] = lk
            return lk

    def reset(self) -> None:
        self.events_by_key.clear()
        self.open_sessions.clear()
        self.last_heartbeat_meta.clear()
        self.context_switches.clear()
        self.distraction_shifts.clear()
        self.comm_shifts.clear()
        self.shifts_date.clear()
        self.focustime_by_user.clear()
        self.custom_blocked_apps.clear()
        self.custom_blocked_domains.clear()
        self.unblocked_defaults.clear()
        self.snoozed_targets.clear()
        self.rule_overrides.clear()
        self.permissions_by_user.clear()
        self.pending_permission_prompt.clear()
        self.pending_permission_pane.clear()
        self.live_ai_suggestions.clear()
        self.ai_quota_by_user.clear()
        with self.ai_lock:
            self.ai_in_flight.clear()
        self.feedback.clear()
        self.goals.clear()
        self.users_by_id.clear()
        self.device_tokens_by_hash.clear()
        self.pair_sessions.clear()
        self._pair_rate_window.clear()
        self.loaded_users.clear()
        self._user_last_access.clear()
        device_token_cache.clear()

    def export_user_state_dict(self, user_id: str) -> dict[str, Any]:
        raw_quota = self.ai_quota_by_user.get(user_id)
        if isinstance(raw_quota, dict) and raw_quota:
            quota_copy = dict(raw_quota)
            if isinstance(raw_quota.get("buckets"), dict):
                quota_copy["buckets"] = dict(raw_quota["buckets"])
        else:
            quota_copy = {}
        return {
            "open_session": self.open_sessions.get(user_id),
            "focustime": self.focustime_by_user.get(user_id),
            "context_switches": int(self.context_switches.get(user_id, 0)),
            "distraction_shifts": int(self.distraction_shifts.get(user_id, 0)),
            "comm_shifts": int(self.comm_shifts.get(user_id, 0)),
            "shifts_date": self.shifts_date.get(user_id, ""),
            "custom_blocked_apps": list(self.custom_blocked_apps.get(user_id, [])),
            "custom_blocked_domains": list(self.custom_blocked_domains.get(user_id, [])),
            "unblocked_defaults": list(self.unblocked_defaults.get(user_id, [])),
            "rule_overrides": dict(self.rule_overrides.get(user_id, {})),
            "goals": [g for g in self.goals if g.get("user_id") == user_id],
            "feedback": [f for f in self.feedback if f.get("user_id") == user_id],
            "ai_quota": quota_copy,
        }

    def apply_user_state_dict(self, user_id: str, data: dict[str, Any]) -> None:
        if data.get("open_session"):
            self.open_sessions[user_id] = data["open_session"]
        else:
            self.open_sessions.pop(user_id, None)
        if data.get("focustime"):
            self.focustime_by_user[user_id] = data["focustime"]
        else:
            self.focustime_by_user.pop(user_id, None)
        self.context_switches[user_id] = int(data.get("context_switches", 0))
        self.distraction_shifts[user_id] = int(data.get("distraction_shifts", 0))
        self.comm_shifts[user_id] = int(data.get("comm_shifts", 0))
        if data.get("shifts_date"):
            self.shifts_date[user_id] = str(data["shifts_date"])
        if data.get("custom_blocked_apps"):
            self.custom_blocked_apps[user_id] = list(data["custom_blocked_apps"])
        if data.get("custom_blocked_domains"):
            self.custom_blocked_domains[user_id] = list(data["custom_blocked_domains"])
        if data.get("unblocked_defaults"):
            self.unblocked_defaults[user_id] = list(data["unblocked_defaults"])
        if data.get("rule_overrides"):
            self.rule_overrides[user_id] = dict(data["rule_overrides"])
        raw_quota = data.get("ai_quota")
        if isinstance(raw_quota, dict) and raw_quota:
            quota_copy = dict(raw_quota)
            if isinstance(raw_quota.get("buckets"), dict):
                quota_copy["buckets"] = dict(raw_quota["buckets"])
            self.ai_quota_by_user[user_id] = quota_copy
        self.goals = [g for g in self.goals if g.get("user_id") != user_id] + list(data.get("goals") or [])
        self.feedback = [f for f in self.feedback if f.get("user_id") != user_id] + list(data.get("feedback") or [])

    def _evict_in_memory_user(self, user_id: str) -> None:
        self.open_sessions.pop(user_id, None)
        self.last_heartbeat_meta.pop(user_id, None)
        self.context_switches.pop(user_id, None)
        self.distraction_shifts.pop(user_id, None)
        self.comm_shifts.pop(user_id, None)
        self.shifts_date.pop(user_id, None)
        self.focustime_by_user.pop(user_id, None)
        self.custom_blocked_apps.pop(user_id, None)
        self.custom_blocked_domains.pop(user_id, None)
        self.unblocked_defaults.pop(user_id, None)
        self.snoozed_targets.pop(user_id, None)
        self.rule_overrides.pop(user_id, None)
        self.permissions_by_user.pop(user_id, None)
        self.pending_permission_prompt.pop(user_id, None)
        self.pending_permission_pane.pop(user_id, None)
        self.live_ai_suggestions.pop(user_id, None)
        self.ai_quota_by_user.pop(user_id, None)
        self.goals = [g for g in self.goals if g.get("user_id") != user_id]
        self.feedback = [f for f in self.feedback if f.get("user_id") != user_id]
        for k in [key for key, ev in self.events_by_key.items() if ev.get("user_id") == user_id]:
            self.events_by_key.pop(k, None)
        self.loaded_users.discard(user_id)
        self._user_last_access.pop(user_id, None)

    def ensure_user_loaded(self, user_id: str, store: Any | None) -> None:
        self._user_last_access[user_id] = time.monotonic()
        if store is None or user_id in self.loaded_users:
            return
        with self.lock_for_user(user_id):
            if user_id in self.loaded_users:
                return
            now_local = datetime.now(DEFAULT_TZ)
            # Load from 24h before local midnight so timezone boundaries are always covered.
            since_utc = (
                datetime.combine(now_local.date(), datetime.min.time(), tzinfo=DEFAULT_TZ) - timedelta(days=1)
            ).astimezone(timezone.utc)
            try:
                store.load_user(self, user_id, since_iso=since_utc.isoformat())
            except Exception:  # noqa: BLE001
                logger.exception("Failed loading user %s from Postgres; continuing in-memory", user_id)
                self.loaded_users.add(user_id)

        # Keep cached users in RAM bounded when serving many users.
        if len(self.loaded_users) > _MAX_CACHED_USERS:
            candidates = sorted(
                (uid for uid in self.loaded_users if uid != user_id),
                key=lambda uid: self._user_last_access.get(uid, 0.0),
            )
            for stale_uid in candidates[: max(1, len(self.loaded_users) - _MAX_CACHED_USERS)]:
                with self.lock_for_user(stale_uid):
                    try:
                        store.flush_user(self, stale_uid)
                    except Exception:  # noqa: BLE001
                        logger.exception("Failed flushing stale user %s before eviction", stale_uid)
                    self._evict_in_memory_user(stale_uid)

    def ensure_daily_shift_window(self, user_id: str, today_str: str) -> None:
        if self.shifts_date.get(user_id) != today_str:
            self.context_switches[user_id] = 0
            self.distraction_shifts[user_id] = 0
            self.comm_shifts[user_id] = 0
            self.shifts_date[user_id] = today_str

    def _read_quota_buckets(self, user_id: str, today_str: str) -> dict[str, int]:
        rec = self.ai_quota_by_user.get(user_id)
        buckets = {name: 0 for name in AI_QUOTA_BUCKETS}
        if not isinstance(rec, dict) or rec.get("date") != today_str:
            return buckets
        raw_buckets = rec.get("buckets")
        if isinstance(raw_buckets, dict):
            for name in AI_QUOTA_BUCKETS:
                try:
                    buckets[name] = max(0, int(raw_buckets.get(name, 0) or 0))
                except (TypeError, ValueError):
                    buckets[name] = 0
        elif "used" in rec:
            # Legacy migration: single {"date": today, "used": N} maps to live_nudge.
            try:
                buckets["live_nudge"] = max(0, int(rec.get("used", 0) or 0))
            except (TypeError, ValueError):
                buckets["live_nudge"] = 0
        return buckets

    def get_ai_quota_status(self, user_id: str, feature: str = "live_nudge") -> dict[str, Any]:
        feat = _validate_quota_feature(feature)
        today_str = datetime.now(DEFAULT_TZ).date().isoformat()
        with self.lock_for_user(user_id):
            used_by_bucket = self._read_quota_buckets(user_id, today_str)
        buckets_status: dict[str, dict[str, int]] = {}
        for name in AI_QUOTA_BUCKETS:
            lim = _openai_daily_limit(name)
            used = used_by_bucket[name]
            buckets_status[name] = {
                "daily_limit": lim,
                "used_today": used,
                "remaining": max(0, lim - used),
            }
        active = buckets_status[feat]
        return {
            "feature": feat,
            "daily_limit": active["daily_limit"],
            "used_today": active["used_today"],
            "remaining": active["remaining"],
            "date": today_str,
            "buckets": buckets_status,
        }

    def can_use_server_openai(
        self,
        user_id: str,
        feature: str = "live_nudge",
        *,
        custom_key_supplied: bool = False,
    ) -> bool:
        feat = _validate_quota_feature(feature)
        if custom_key_supplied:
            return True
        return self.get_ai_quota_status(user_id, feature=feat)["remaining"] > 0

    def record_server_openai_call(
        self,
        user_id: str,
        feature: str = "live_nudge",
        *,
        custom_key_supplied: bool = False,
    ) -> dict[str, Any]:
        feat = _validate_quota_feature(feature)
        if custom_key_supplied:
            return self.get_ai_quota_status(user_id, feature=feat)
        today_str = datetime.now(DEFAULT_TZ).date().isoformat()
        with self.lock_for_user(user_id):
            buckets = self._read_quota_buckets(user_id, today_str)
            buckets[feat] = buckets.get(feat, 0) + 1
            self.ai_quota_by_user[user_id] = {"date": today_str, "buckets": buckets}
        return self.get_ai_quota_status(user_id, feature=feat)

    def finalize_open_session(self, user_id: str) -> dict[str, Any] | None:
        sess = self.open_sessions.pop(user_id, None)
        if not sess:
            return None
        idem = sess["idempotency_key"]
        self.events_by_key[idem] = {
            "idempotency_key": idem,
            "user_id": user_id,
            "source": sess["source"],
            "app_name": sess["app_name"],
            "domain": sess["domain"],
            "title": sess["title"],
            "category": sess["category"],
            "productivity_level": sess["productivity_level"],
            "url": sess["url"],
            "start_time": sess["start_dt"].astimezone(timezone.utc).isoformat(),
            "end_time": sess["end_dt"].astimezone(timezone.utc).isoformat(),
            "duration_sec": round(float(sess["duration_sec"]), 2),
            "hidden_duration_sec": 0.0,
            "tab_switches": 0,
            "is_passive_reading": False,
        }
        return self.events_by_key[idem]

    @staticmethod
    def _normalize_target_key(raw: str) -> str:
        clean = sanitize_text(raw).strip()
        if not clean:
            return ""
        yt = parse_youtube_link(url=clean)
        if yt["is_youtube"]:
            if yt["is_shorts"]:
                return "youtube.com/shorts"
            if yt["is_gaming_subdomain"]:
                return "gaming.youtube.com"
            if yt["video_id"]:
                return f"yt:v:{yt['video_id'].lower()}"
        low = clean.lower()
        if low.startswith("www."):
            low = low[4:]
        return low

    def get_active_snoozes(self, user_id: str, now_utc: datetime | None = None) -> dict[str, int]:
        now = now_utc or datetime.now(timezone.utc)
        raw = self.snoozed_targets.get(user_id)
        if not raw:
            return {}
        active: dict[str, int] = {}
        expired: list[str] = []
        for key, exp in raw.items():
            rem = int(round((exp - now).total_seconds()))
            if rem > 0:
                active[key] = rem
            else:
                expired.append(key)
        for k in expired:
            raw.pop(k, None)
        return active

    def is_target_snoozed(
        self,
        user_id: str,
        *,
        blocked_target: str = "",
        domain: str = "",
        app_name: str = "",
        yt_video_id: str = "",
        now_utc: datetime | None = None,
    ) -> int:
        active = self.get_active_snoozes(user_id, now_utc=now_utc)
        if not active:
            return 0
        if "__all__" in active:
            return active["__all__"]

        candidates: list[str] = []
        for raw_val in (blocked_target, domain, app_name):
            norm = self._normalize_target_key(raw_val)
            if norm:
                candidates.append(norm)
        if yt_video_id:
            candidates.append(f"yt:v:{yt_video_id.strip().lower()}")
        if domain:
            dom_low = domain.strip().lower().removeprefix("www.")
            candidates.append(dom_low)
            for snooze_key, rem in active.items():
                if "." in snooze_key and not snooze_key.startswith("yt:") and (
                    dom_low == snooze_key or dom_low.endswith(f".{snooze_key}")
                ):
                    return rem
        for c in candidates:
            if c in active:
                return active[c]
        return 0

    def get_focustime_state(self, user_id: str, now_utc: datetime | None = None) -> dict[str, Any]:
        now = now_utc or datetime.now(timezone.utc)
        ft = self.focustime_by_user.get(user_id)
        extra_apps = list(self.custom_blocked_apps.get(user_id, []))
        extra_doms = list(self.custom_blocked_domains.get(user_id, []))
        unblocked = list(self.unblocked_defaults.get(user_id, []))
        unblocked_set = {x.lower() for x in unblocked}
        merged_apps = [
            a for a in dict.fromkeys(list(DEFAULT_BLOCKED_APPS) + extra_apps)
            if a.lower() not in unblocked_set
        ]
        base_doms = ft["blocked_domains"] if ft and ft.get("blocked_domains") else list(DEFAULT_BLOCKED_DOMAINS)
        merged_doms = [
            d for d in dict.fromkeys(list(base_doms) + extra_doms)
            if d.lower() not in unblocked_set
        ]
        active_snoozes = self.get_active_snoozes(user_id, now_utc=now)

        base_payload = {
            "blocked_attempts": int(ft.get("blocked_attempts", 0)) if ft else 0,
            "blocked_apps": merged_apps,
            "blocked_domains": merged_doms,
            "custom_blocked_apps": extra_apps,
            "custom_blocked_domains": extra_doms,
            "unblocked_defaults": unblocked,
            "level2_comm_domains": list(COMM_DOMAINS),
            "level2_comm_apps": list(COMM_MARKERS),
            "snoozed_targets": active_snoozes,
        }

        if not ft or not ft.get("is_active"):
            return {
                "is_active": False,
                "remaining_sec": 0,
                "target_minutes": int(ft.get("target_minutes", 30)) if ft else 30,
                "block_level": int(ft.get("block_level", 1)) if ft else 1,
                **base_payload,
            }
        rem = int(round((ft["ends_at"] - now).total_seconds()))
        if rem <= 0:
            ft["is_active"] = False
            return {
                "is_active": False,
                "remaining_sec": 0,
                "target_minutes": ft["target_minutes"],
                "block_level": ft.get("block_level", 1),
                **base_payload,
            }
        return {
            "is_active": True,
            "remaining_sec": rem,
            "target_minutes": ft["target_minutes"],
            "block_level": ft.get("block_level", 1),
            **base_payload,
        }


repo = RescueTimeStateRepository()


@asynccontextmanager
async def _lifespan(_app: FastAPI):  # noqa: ANN202
    if persistence_store is not None:
        try:
            persistence_store.ensure_schema()
            persistence_store.start(repo)
        except Exception:  # noqa: BLE001 - keep serving in-memory if DB is unreachable
            logger.exception("PostgreSQL unavailable at startup; running in-memory only")
    yield
    if persistence_store is not None:
        persistence_store.stop(repo)


app = FastAPI(
    title="LifeAnalytics RescueTime AI Backend",
    version="5.0.0",
    description="Multi-User Google + Neon RescueTime Heartbeat Merger, 2-Level FocusTime & OpenAI Quota",
    lifespan=_lifespan,
)


def _resolve_device_token(raw_token: str) -> AuthContext | None:
    if not raw_token.startswith("la_dev_"):
        return None
    th = hash_token(raw_token)
    cached = device_token_cache.get(th)
    if cached is not None:
        return AuthContext(
            user_id=str(cached["user_id"]),
            auth_kind="device",
            is_admin=False,
            email=str(cached.get("email", "")),
            display_name=str(cached.get("display_name", "")),
        )

    found: dict[str, Any] | None = None
    if persistence_store is not None:
        try:
            found = persistence_store.resolve_device_token(th)
        except Exception:  # noqa: BLE001
            logger.exception("Failed resolving device token in Postgres")
    if found is None:
        mem = repo.device_tokens_by_hash.get(th)
        if mem and not mem.get("revoked_at"):
            u = repo.users_by_id.get(mem["user_id"], {})
            found = {
                "token_id": mem["token_id"],
                "user_id": mem["user_id"],
                "device_name": mem["device_name"],
                "email": u.get("email", ""),
                "display_name": u.get("display_name", ""),
            }
    if not found:
        return None
    device_token_cache.put(th, found)
    return AuthContext(
        user_id=str(found["user_id"]),
        auth_kind="device",
        is_admin=False,
        email=str(found.get("email", "")),
        display_name=str(found.get("display_name", "")),
    )


def _extract_auth_context(request: Request) -> AuthContext | None:
    auth_hdr = (request.headers.get("authorization") or "").strip()
    bearer = ""
    if auth_hdr.lower().startswith("bearer "):
        bearer = auth_hdr[7:].strip()

    device_hdr = (request.headers.get("x-device-token") or "").strip()
    api_key_hdr = (request.headers.get("x-api-key") or request.query_params.get("api_key") or "").strip()

    # Check user-scoped tokens first (`la_sess_...` or `la_dev_...`) across standard headers.
    for candidate in (bearer, device_hdr, api_key_hdr):
        if not candidate:
            continue
        if candidate.startswith("la_sess_"):
            ctx = verify_session_token(candidate)
            if ctx is not None:
                return ctx
        elif candidate.startswith("la_dev_"):
            ctx = _resolve_device_token(candidate)
            if ctx is not None:
                return ctx

    # Server-to-server admin BFF key (`LIFE_API_KEY`).
    expected_admin = os.getenv("LIFE_API_KEY", "").strip()
    if expected_admin and api_key_hdr and hmac.compare_digest(api_key_hdr.encode(), expected_admin.encode()):
        return AuthContext(user_id="local_user", auth_kind="admin", is_admin=True)

    # Local dev mode (no LIFE_API_KEY / AUTH_SECRET set) and no invalid token explicitly sent.
    if not is_cloud_auth_enforced() and not bearer and not device_hdr:
        return AuthContext(user_id="local_user", auth_kind="local", is_admin=True)
    return None


_PUBLIC_API_PATHS = {
    "/api/v1/auth/pair-sessions/init",
    "/api/v1/auth/pair-sessions/claim",
}


@app.middleware("http")
async def _authenticate_api_requests(request: Request, call_next):  # noqa: ANN001, ANN202
    """Enforce `LIFE_API_KEY` or user-scoped Bearer/Device Token on every `/api/*` endpoint."""
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        if request.url.path in _PUBLIC_API_PATHS:
            return await call_next(request)
        ctx = _extract_auth_context(request)
        if ctx is None:
            return JSONResponse(status_code=401, content={"detail": "Missing or invalid credentials"})
        request.state.auth = ctx
    return await call_next(request)


# Added last => outermost, so even 401/403 responses carry CORS headers for browser clients.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _auth_for(request: Request) -> AuthContext:
    return getattr(request.state, "auth", AuthContext(user_id="local_user", auth_kind="local", is_admin=True))


def _flush_user_best_effort(user_id: str) -> None:
    if persistence_store is not None:
        try:
            persistence_store.flush_user(repo, user_id)
        except Exception:  # noqa: BLE001
            logger.exception("Immediate user flush failed for %s", user_id)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_comm_context(app_name: str, domain: str, title: str) -> bool:
    hay = f"{app_name} {domain} {title}".lower()
    return any(m in hay for m in COMM_MARKERS)


def _resolve_os_platform(raw_os: str = "", source: str = "", *, fallback_to_host: bool = False) -> str:
    norm = (raw_os or "").strip().lower()
    if norm and norm != "auto":
        if norm.startswith("win") or norm in {"cygwin", "msys", "nt"}:
            return "windows"
        if norm in {"macos", "darwin", "mac", "osx"}:
            return "macos"
        if norm.startswith("linux"):
            return "linux"
    src = (source or "").strip().lower()
    if src == "windows_native_app":
        return "windows"
    if src == "macos_native_app":
        return "macos"
    if fallback_to_host:
        if sys.platform == "win32":
            return "windows"
        if sys.platform == "darwin":
            return "macos"
        if sys.platform.startswith("linux"):
            return "linux"
        return sys.platform
    return ""


def _schedule_live_ai_suggestion(
    user_id: str,
    current_activity: dict[str, Any],
    today_summary: dict[str, Any],
    focustime: dict[str, Any],
) -> dict[str, Any]:
    """
    Ensure `repo.live_ai_suggestions[user_id]` is populated immediately (<1ms)
    and refresh via OpenAI in background only when within per-user daily quota.
    """
    ctx_key = (
        f"{current_activity.get('os_platform', '')}|"
        f"{current_activity.get('app_name', '')}|"
        f"{current_activity.get('domain', '')}|"
        f"{current_activity.get('productivity_level', 0)}"
    )
    now_mono = time.monotonic()
    existing = repo.live_ai_suggestions.get(user_id)

    if existing is None:
        seed = OpenAIStudyCoach(api_key="").generate_live_nudge(
            current_activity=current_activity,
            today_summary=today_summary,
            focustime=focustime,
        )
        existing = {**seed, "context_key": ctx_key, "mono_ts": 0.0}
        repo.live_ai_suggestions[user_id] = existing

    if bool(current_activity.get("is_idle", False)):
        return {k: v for k, v in existing.items() if k != "mono_ts"}

    coach = OpenAIStudyCoach()
    quota_ok = repo.can_use_server_openai(user_id, feature="live_nudge")
    elapsed = now_mono - float(existing.get("mono_ts", 0.0))
    context_changed = existing.get("context_key") != ctx_key
    needs_upgrade = existing.get("provider") == "rule_fallback" and coach.is_configured and quota_ok and elapsed >= 4.0
    should_refresh = context_changed or elapsed >= 90.0 or needs_upgrade

    if should_refresh:
        if not quota_ok or not coach.is_configured:
            if context_changed or elapsed >= 90.0:
                fallback = OpenAIStudyCoach(api_key="").generate_live_nudge(
                    current_activity=current_activity,
                    today_summary=today_summary,
                    focustime=focustime,
                )
                repo.live_ai_suggestions[user_id] = {
                    **fallback,
                    "context_key": ctx_key,
                    "mono_ts": now_mono,
                }
        else:
            should_spawn = False
            with repo.ai_lock:
                if user_id not in repo.ai_in_flight:
                    repo.ai_in_flight.add(user_id)
                    should_spawn = True

            if should_spawn:
                cur_copy = dict(current_activity)
                tod_copy = dict(today_summary)
                ft_copy = dict(focustime)

                def _bg_worker() -> None:
                    try:
                        worker_coach = OpenAIStudyCoach()
                        fresh = worker_coach.generate_live_nudge(
                            current_activity=cur_copy,
                            today_summary=tod_copy,
                            focustime=ft_copy,
                        )
                        if worker_coach.last_used_remote_call:
                            repo.record_server_openai_call(user_id, feature="live_nudge")
                        repo.live_ai_suggestions[user_id] = {
                            **fresh,
                            "context_key": ctx_key,
                            "mono_ts": time.monotonic(),
                        }
                    finally:
                        with repo.ai_lock:
                            repo.ai_in_flight.discard(user_id)

                threading.Thread(target=_bg_worker, daemon=True).start()

    return {k: v for k, v in repo.live_ai_suggestions[user_id].items() if k != "mono_ts"}


_DASHBOARD_ASSETS_DIR = Path(__file__).resolve().parents[2] / "dashboard" / "assets"
_PORTAL_VIDEO_ASSETS: dict[str, str] = {
    "lifeanalytics_promo.mp4": "video/mp4",
    "lifeanalytics_promo_poster.jpg": "image/jpeg",
}


@app.get("/assets/{asset_name}", include_in_schema=False)
def serve_portal_asset(asset_name: str) -> FileResponse:
    media_type = _PORTAL_VIDEO_ASSETS.get(asset_name)
    if not media_type:
        raise HTTPException(status_code=404, detail="Asset not found")
    target = _DASHBOARD_ASSETS_DIR / asset_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(path=target, media_type=media_type)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def render_deepwork_web_portal() -> HTMLResponse:
    streamlit_url = os.getenv("STREAMLIT_DASHBOARD_URL", "http://127.0.0.1:8501")
    return HTMLResponse(content=build_deepwork_portal_html(streamlit_url=streamlit_url))


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "edition": "rescuetime-ai-v7-multiuser",
        "openai_server_key_configured": OpenAIStudyCoach().is_configured,
        "openai_daily_limit_per_user": _openai_daily_limit("live_nudge"),
        "openai_daily_limits": {name: _openai_daily_limit(name) for name in AI_QUOTA_BUCKETS},
        "persistence": "postgres" if persistence_store is not None else "memory",
        "persistence_direct_migrations": bool(persistence_store and persistence_store.has_separate_unpooled),
        "api_key_required": is_cloud_auth_enforced(),
    }


# ---------------------------------------------------------------------- Auth & Device Tokens
@app.post("/api/v1/auth/session")
def exchange_user_session(req: AuthSessionExchangeRequest, request: Request) -> dict[str, Any]:
    """Trusted BFF endpoint (called by Streamlit with `X-API-Key`) to upsert a Google user and mint a scoped JWT."""
    auth = _auth_for(request)
    if not auth.is_admin:
        raise HTTPException(status_code=403, detail="Admin X-API-Key required for session exchange")

    prov = req.provider.strip().lower()
    if prov == "local":
        user_id = "local_user"
    else:
        user_id = derive_google_user_id(req.subject, req.email)

    clean_email = "".join(ch for ch in req.email.strip().lower() if ch.isprintable() and not ch.isspace())[:200]
    clean_name = sanitize_text(req.display_name).strip()[:120] or clean_email.split("@")[0] or "User"
    clean_avatar = sanitize_url(req.avatar_url)[:500]
    email_hash = hashlib.sha256(clean_email.encode("utf-8")).hexdigest() if clean_email else ""

    if persistence_store is not None:
        profile = persistence_store.upsert_user(
            user_id=user_id,
            email_hash=email_hash,
            email=clean_email,
            display_name=clean_name,
            avatar_url=clean_avatar,
            timezone_name=req.timezone,
        )
    else:
        profile = {
            "user_id": user_id,
            "email": clean_email,
            "display_name": clean_name,
            "avatar_url": clean_avatar,
            "timezone": req.timezone,
        }
    repo.users_by_id[user_id] = profile
    repo.ensure_user_loaded(user_id, persistence_store)

    token, expires_at = issue_session_token(
        user_id=user_id,
        email=clean_email,
        display_name=clean_name,
    )
    return {
        **profile,
        "session_token": token,
        "expires_at": expires_at,
        "ai_quota": repo.get_ai_quota_status(user_id, feature="live_nudge"),
    }


@app.get("/api/v1/auth/me")
def get_current_user(request: Request, user_id: str = Query(default="local_user")) -> dict[str, Any]:
    auth = _auth_for(request)
    uid = resolve_effective_user_id(user_id, auth)
    repo.ensure_user_loaded(uid, persistence_store)
    profile: dict[str, Any] | None = repo.users_by_id.get(uid)
    if profile is None and persistence_store is not None:
        try:
            profile = persistence_store.get_user(uid)
        except Exception:  # noqa: BLE001
            profile = None
    return {
        "user_id": uid,
        "auth_kind": auth.auth_kind,
        "email": (profile or {}).get("email") or auth.email,
        "display_name": (profile or {}).get("display_name") or auth.display_name or uid,
        "avatar_url": (profile or {}).get("avatar_url", ""),
        "ai_quota": repo.get_ai_quota_status(uid, feature="live_nudge"),
    }


@app.post("/api/v1/auth/device-tokens")
def create_user_device_token(req: DeviceTokenCreateRequest, request: Request) -> dict[str, Any]:
    auth = _auth_for(request)
    uid = resolve_effective_user_id(req.user_id, auth)
    repo.ensure_user_loaded(uid, persistence_store)

    raw_token, token_id, token_hash, token_prefix = generate_device_token()
    clean_name = sanitize_text(req.device_name).strip()[:100] or "LifeAnalytics Device"
    created_at = datetime.now(timezone.utc).isoformat()

    if persistence_store is not None:
        meta = persistence_store.create_device_token(
            token_id=token_id,
            user_id=uid,
            token_hash=token_hash,
            token_prefix=token_prefix,
            device_name=clean_name,
        )
    else:
        meta = {
            "token_id": token_id,
            "user_id": uid,
            "token_prefix": token_prefix,
            "device_name": clean_name,
            "created_at": created_at,
        }
        repo.device_tokens_by_hash[token_hash] = {
            **meta,
            "token_hash": token_hash,
            "revoked_at": None,
        }

    return {
        **meta,
        "token": raw_token,
    }


@app.get("/api/v1/auth/device-tokens")
def list_user_device_tokens(request: Request, user_id: str = Query(default="local_user")) -> dict[str, Any]:
    auth = _auth_for(request)
    uid = resolve_effective_user_id(user_id, auth)
    if persistence_store is not None:
        tokens = persistence_store.list_device_tokens(uid)
    else:
        tokens = [
            {
                "token_id": m["token_id"],
                "token_prefix": m["token_prefix"],
                "device_name": m["device_name"],
                "created_at": m["created_at"],
                "last_used_at": m.get("last_used_at"),
            }
            for m in repo.device_tokens_by_hash.values()
            if m["user_id"] == uid and not m.get("revoked_at")
        ]
    return {"user_id": uid, "tokens": tokens}


@app.delete("/api/v1/auth/device-tokens/{token_id}")
def revoke_user_device_token(
    token_id: str,
    request: Request,
    user_id: str = Query(default="local_user"),
) -> dict[str, Any]:
    auth = _auth_for(request)
    uid = resolve_effective_user_id(user_id, auth)
    revoked = False
    if persistence_store is not None:
        revoked = persistence_store.revoke_device_token(user_id=uid, token_id=token_id)
    for m in repo.device_tokens_by_hash.values():
        if m["token_id"] == token_id and m["user_id"] == uid and not m.get("revoked_at"):
            m["revoked_at"] = datetime.now(timezone.utc).isoformat()
            revoked = True
    device_token_cache.invalidate_user(uid)
    if not revoked:
        raise HTTPException(status_code=404, detail="Device token not found")
    return {"status": "revoked", "token_id": token_id, "user_id": uid}


_PAIR_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _check_pair_rate_limit(request: Request, bucket: str, max_hits: int = 90) -> None:
    fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    ip = fwd or (request.client.host if request.client else "unknown")
    key = f"{bucket}:{ip}"
    now_m = time.monotonic()
    with repo.ai_lock:
        if len(repo._pair_rate_window) > 4096:
            repo._pair_rate_window.clear()
        hits = [ts for ts in repo._pair_rate_window.get(key, []) if now_m - ts < 60.0]
        if len(hits) >= max_hits:
            raise HTTPException(status_code=429, detail="Too many pairing requests; retry shortly")
        hits.append(now_m)
        repo._pair_rate_window[key] = hits


def _normalize_pair_code(raw: str) -> str:
    clean = raw.strip().upper().replace("-", "")
    if not _PAIR_CODE_RE.match(clean):
        raise HTTPException(status_code=422, detail="Invalid pair_code format")
    return clean


@app.post("/api/v1/auth/pair-sessions/init")
def init_pair_session(req: PairSessionInitRequest, request: Request) -> dict[str, Any]:
    """Public PKCE pairing initializer called by a fresh macOS app or Chrome Extension on launch."""
    _check_pair_rate_limit(request, "pair_init", max_hits=60)
    pair_code = _normalize_pair_code(req.pair_code)
    ch = req.claim_challenge.strip().lower()
    if not _SHA256_HEX_RE.match(ch):
        raise HTTPException(status_code=422, detail="claim_challenge must be 64-char SHA-256 hex")

    clean_dev = sanitize_text(req.device_name).strip()[:100] or "LifeAnalytics Device"
    now_utc = datetime.now(timezone.utc)
    expires_at = now_utc + timedelta(minutes=10)

    if persistence_store is not None:
        persistence_store.init_pair_session(
            pair_code=pair_code,
            claim_challenge=ch,
            device_name=clean_dev,
            expires_at_iso=expires_at.isoformat(),
        )
    else:
        with repo.ai_lock:
            if pair_code not in repo.pair_sessions:
                repo.pair_sessions[pair_code] = {
                    "pair_code": pair_code,
                    "claim_challenge": ch,
                    "device_name": clean_dev,
                    "user_id": "",
                    "wrapped_token": "",
                    "user_email": "",
                    "user_display_name": "",
                    "failed_attempts": 0,
                    "expires_at": expires_at,
                    "approved_at": None,
                    "claimed_at": None,
                }
    return {"pair_code": pair_code, "status": "pending", "expires_at": expires_at.isoformat()}


@app.post("/api/v1/auth/pair-sessions/approve")
def approve_pair_session(req: PairSessionApproveRequest, request: Request) -> dict[str, Any]:
    """Authenticated endpoint called by Streamlit after Google login to mint & lock a Device Token."""
    auth = _auth_for(request)
    uid = resolve_effective_user_id(req.user_id, auth)
    repo.ensure_user_loaded(uid, persistence_store)

    pair_code = _normalize_pair_code(req.pair_code)
    ch = req.claim_challenge.strip().lower()
    if ch and not _SHA256_HEX_RE.match(ch):
        raise HTTPException(status_code=422, detail="claim_challenge must be 64-char SHA-256 hex")

    clean_dev = sanitize_text(req.device_name).strip()[:100]
    profile: dict[str, Any] | None = repo.users_by_id.get(uid)
    if profile is None and persistence_store is not None:
        try:
            profile = persistence_store.get_user(uid)
        except Exception:  # noqa: BLE001
            profile = None
    user_email = str((profile or {}).get("email") or auth.email or "")
    user_name = str((profile or {}).get("display_name") or auth.display_name or uid)

    raw_token, token_id, token_hash, token_prefix = generate_device_token()
    effective_dev = clean_dev or "LifeAnalytics Device"
    wrapped = wrap_pair_secret(raw_token, pair_code)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=10)

    if persistence_store is not None:
        persistence_store.create_device_token(
            token_id=token_id,
            user_id=uid,
            token_hash=token_hash,
            token_prefix=token_prefix,
            device_name=effective_dev,
        )
        try:
            res = persistence_store.approve_pair_session(
                pair_code=pair_code,
                claim_challenge=ch,
                user_id=uid,
                wrapped_token=wrapped,
                device_name=clean_dev,
                user_email=user_email,
                user_display_name=user_name,
                expires_at_iso=expires_at.isoformat(),
            )
        except ValueError as exc:
            persistence_store.revoke_device_token(user_id=uid, token_id=token_id)
            reason = str(exc)
            if reason == "already_claimed":
                raise HTTPException(status_code=410, detail="Pair code already claimed") from exc
            if reason == "expired":
                raise HTTPException(status_code=410, detail="Pair code expired") from exc
            if reason == "missing_challenge":
                raise HTTPException(
                    status_code=404,
                    detail="Pair code not initialized yet; open the link from the desktop app or retry",
                ) from exc
            raise HTTPException(status_code=409, detail="Pair challenge mismatch") from exc
    else:
        with repo.ai_lock:
            row = repo.pair_sessions.get(pair_code)
            now_utc = datetime.now(timezone.utc)
            if row is not None:
                if row.get("claimed_at") is not None:
                    raise HTTPException(status_code=410, detail="Pair code already claimed")
                if row["expires_at"] <= now_utc:
                    raise HTTPException(status_code=410, detail="Pair code expired")
                if ch and row.get("claim_challenge") and not hmac.compare_digest(row["claim_challenge"], ch):
                    raise HTTPException(status_code=409, detail="Pair challenge mismatch")
                effective_dev = clean_dev or row.get("device_name") or "LifeAnalytics Device"
                row.update(
                    {
                        "user_id": uid,
                        "wrapped_token": wrapped,
                        "device_name": effective_dev,
                        "user_email": user_email,
                        "user_display_name": user_name,
                        "approved_at": now_utc,
                        "expires_at": expires_at,
                    }
                )
            else:
                if not ch:
                    raise HTTPException(
                        status_code=404,
                        detail="Pair code not initialized yet; open the link from the desktop app or retry",
                    )
                repo.pair_sessions[pair_code] = {
                    "pair_code": pair_code,
                    "claim_challenge": ch,
                    "device_name": effective_dev,
                    "user_id": uid,
                    "wrapped_token": wrapped,
                    "user_email": user_email,
                    "user_display_name": user_name,
                    "failed_attempts": 0,
                    "expires_at": expires_at,
                    "approved_at": now_utc,
                    "claimed_at": None,
                }
            repo.device_tokens_by_hash[token_hash] = {
                "token_id": token_id,
                "user_id": uid,
                "token_prefix": token_prefix,
                "device_name": effective_dev,
                "created_at": now_utc.isoformat(),
                "token_hash": token_hash,
                "revoked_at": None,
            }
            res = {"pair_code": pair_code, "device_name": effective_dev, "status": "approved"}

    return {
        **res,
        "user_id": uid,
        "email": user_email,
        "display_name": user_name,
        "token_id": token_id,
        "token_prefix": token_prefix,
        "token": raw_token,
    }


@app.post("/api/v1/auth/pair-sessions/claim")
def claim_pair_session(req: PairSessionClaimRequest, request: Request) -> dict[str, Any]:
    """Public PKCE claim endpoint polled by `LifeAnalytics.app` / Chrome Extension until approved."""
    _check_pair_rate_limit(request, "pair_claim", max_hits=120)
    pair_code = _normalize_pair_code(req.pair_code)
    computed_ch = hashlib.sha256(req.claim_verifier.strip().encode("utf-8")).hexdigest()

    if persistence_store is not None:
        res = persistence_store.claim_pair_session(pair_code=pair_code, claim_challenge=computed_ch)
    else:
        with repo.ai_lock:
            row = repo.pair_sessions.get(pair_code)
            now_utc = datetime.now(timezone.utc)
            if row is None:
                res = {"status": "pending"}
            elif row.get("claimed_at") is not None:
                res = {"status": "claimed"}
            elif row["expires_at"] <= now_utc:
                res = {"status": "expired"}
            elif row.get("approved_at") is None or not row.get("wrapped_token"):
                res = {"status": "pending"}
            elif int(row.get("failed_attempts", 0)) >= 5:
                res = {"status": "locked"}
            elif not hmac.compare_digest(row["claim_challenge"], computed_ch):
                row["failed_attempts"] = int(row.get("failed_attempts", 0)) + 1
                res = {"status": "invalid_verifier"}
            else:
                wrapped_tok = str(row["wrapped_token"])
                row["claimed_at"] = now_utc
                row["wrapped_token"] = ""
                res = {
                    "status": "approved",
                    "wrapped_token": wrapped_tok,
                    "user_id": row["user_id"],
                    "email": row.get("user_email", ""),
                    "display_name": row.get("user_display_name", ""),
                    "device_name": row.get("device_name", ""),
                }

    st_val = res["status"]
    if st_val == "pending":
        return {"status": "pending", "pair_code": pair_code}
    if st_val in ("expired", "claimed", "locked"):
        raise HTTPException(status_code=410, detail=f"Pair session {st_val}")
    if st_val == "invalid_verifier":
        raise HTTPException(status_code=403, detail="Invalid PKCE claim_verifier")

    raw_token = unwrap_pair_secret(str(res["wrapped_token"]), pair_code)
    return {
        "status": "approved",
        "pair_code": pair_code,
        "device_token": raw_token,
        "user_id": res["user_id"],
        "email": res.get("email", ""),
        "display_name": res.get("display_name", ""),
        "device_name": res.get("device_name", ""),
    }


# ---------------------------------------------------------------------- Live Tracking & FocusTime
@app.post("/api/v1/live/heartbeat")
def ingest_live_heartbeat(hb: LiveHeartbeatRequest, request: Request) -> dict[str, Any]:
    """Real-time RescueTime heartbeat processor & Continuous Interval Merger (isolated per user)."""
    auth = _auth_for(request)
    uid = resolve_effective_user_id(hb.user_id, auth)
    repo.ensure_user_loaded(uid, persistence_store)

    now_utc = _ensure_utc(hb.timestamp)
    now_local = now_utc.astimezone(DEFAULT_TZ)

    with repo.lock_for_user(uid):
        repo.ensure_daily_shift_window(uid, now_local.date().isoformat())
        ft_state = repo.get_focustime_state(uid, now_utc)
        trigger_prompt = bool(repo.pending_permission_prompt.pop(uid, False))
        trigger_pane = repo.pending_permission_pane.pop(uid, "") if trigger_prompt else ""
        trigger_settings_uri = _windows_settings_uri_for_pane(trigger_pane) if trigger_prompt else ""

        resolved_hb_os = _resolve_os_platform(hb.os_platform, hb.source, fallback_to_host=False)
        prev_perm = repo.permissions_by_user.get(uid, {})
        effective_os = resolved_hb_os or str(prev_perm.get("os_platform") or "")
        if (
            hb.ax_trusted is not None
            or hb.uia_available is not None
            or hb.automation_status is not None
            or bool(resolved_hb_os)
        ):
            repo.permissions_by_user[uid] = {
                "os_platform": effective_os,
                "ax_trusted": hb.ax_trusted if hb.ax_trusted is not None else prev_perm.get("ax_trusted"),
                "uia_available": (
                    hb.uia_available if hb.uia_available is not None else prev_perm.get("uia_available")
                ),
                "automation_status": hb.automation_status or prev_perm.get("automation_status", "unknown"),
                "updated_at": now_utc.isoformat(),
            }

        if is_excluded_web_source(hb.window_title, hb.url or hb.domain, hb.app_name):
            return {
                "status": "ignored_privacy_blacklist",
                "user_id": uid,
                "is_idle": False,
                "trigger_permission_prompt": trigger_prompt,
                "permission_settings_uri": trigger_settings_uri,
                "focustime": {**ft_state, "should_block": False},
            }

        clean_app = sanitize_text(hb.app_name)[:120] or ("Browser" if hb.domain else "Desktop")
        clean_domain = sanitize_text(hb.domain).lower().removeprefix("www.")[:180]
        clean_title = sanitize_text(hb.window_title)[:255] or clean_domain or clean_app
        clean_url = sanitize_url(hb.url)

        is_idle = bool(hb.idle_seconds >= 120.0 and not hb.is_audible)
        user_overrides = repo.rule_overrides.get(uid, {})

        coach = OpenAIStudyCoach()
        clean_app_cat = sanitize_text(hb.app_category).lower()[:120]
        cls_info = coach.classify_activity(
            title=clean_title,
            app_name=clean_app,
            domain=clean_domain,
            app_category=clean_app_cat,
            custom_overrides=user_overrides,
            allow_remote=repo.can_use_server_openai(uid, feature="heartbeat_classify"),
            url=clean_url,
        )
        if coach.last_used_remote_call:
            repo.record_server_openai_call(uid, feature="heartbeat_classify")

        prod_level = int(cls_info["productivity_level"])
        category = str(cls_info["category"])
        cls_reason = str(cls_info.get("reason") or "")
        is_comm = _is_comm_context(clean_app, clean_domain, clean_title)
        yt_info = parse_youtube_link(url=clean_url or hb.url, domain=clean_domain, title=clean_title)

        block_lvl = int(ft_state.get("block_level", 1))
        should_block = False
        blocked_target = ""
        dynamic_block_key = ""
        dash_url = (
            os.getenv("STREAMLIT_DASHBOARD_URL", "https://deep-work-time.streamlit.app")
            or "https://deep-work-time.streamlit.app"
        )
        dash_host = (urlparse(dash_url).hostname or "").lower().lstrip("www.")
        is_safe_search_domain = (
            clean_domain in {"google.com", "google.com.vn", "duckduckgo.com", "bing.com"}
            or clean_domain.endswith(".google.com")
            or clean_domain.endswith(".google.com.vn")
        )
        is_own_shield = (
            "focustime_blocked=1" in (hb.url or "")
            or clean_domain in {"127.0.0.1", "localhost", "deep-work-time.streamlit.app"}
            or (bool(dash_host) and clean_domain == dash_host)
            or "lifeanalytics" in clean_app.lower()
            or "lifeanalytics" in clean_title.lower()
        )
        snooze_remaining_sec = 0
        unblocked_set = {x.lower() for x in ft_state.get("unblocked_defaults", [])}
        explicitly_unblocked = bool(
            (clean_domain and any(clean_domain == ub or clean_domain.endswith(f".{ub}") for ub in unblocked_set))
            or (clean_app and clean_app.lower() in unblocked_set)
        )
        if ft_state["is_active"] and not is_own_shield and not is_safe_search_domain and not explicitly_unblocked:
            url_lower = (clean_url or hb.url or "").lower()
            title_lower = clean_title.lower()
            app_lower = clean_app.lower()
            is_mixed_youtube = bool(yt_info["is_youtube"] and clean_domain in YOUTUBE_MIXED_DOMAINS)

            if is_mixed_youtube:
                # Never blanket-block mixed YouTube hosts; only match explicit per-video / subpath entries
                yt_vid_low = yt_info["video_id"].lower()
                domain_matched = any(
                    (
                        bd not in YOUTUBE_MIXED_DOMAINS
                        and (
                            (yt_vid_low and yt_vid_low in bd.lower())
                            or ("/" in bd and bd.lower() in url_lower)
                        )
                    )
                    for bd in ft_state["blocked_domains"]
                )
            else:
                domain_matched = any(
                    clean_domain == bd or clean_domain.endswith(f".{bd}") or bd in clean_domain
                    for bd in ft_state["blocked_domains"]
                    if clean_domain and bd not in YOUTUBE_MIXED_DOMAINS
                )

            app_matched = any(
                app_lower == ba.lower() or ba.lower() in app_lower
                for ba in ft_state.get("blocked_apps", [])
                if ba
            )
            os_game_cat = "game" in clean_app_cat or "entertainment" in clean_app_cat
            shorts_matched = (
                yt_info["is_shorts"]
                or "youtube.com/shorts" in url_lower
                or "#shorts" in title_lower
            )
            if prod_level == -2 or domain_matched or app_matched or os_game_cat or shorts_matched:
                should_block = True
            elif block_lvl >= 2 and (prod_level <= -1 or is_comm):
                should_block = True

            if should_block:
                if yt_info["is_youtube"]:
                    if shorts_matched:
                        blocked_target = "youtube.com/shorts"
                    elif yt_info["is_gaming_subdomain"]:
                        blocked_target = "gaming.youtube.com"
                    elif yt_info["video_id"]:
                        blocked_target = f"youtube.com/watch?v={yt_info['video_id']}"
                        dynamic_block_key = yt_info["dynamic_block_key"]
                    else:
                        blocked_target = "YouTube (Game / Giải trí)"
                else:
                    blocked_target = clean_domain or clean_app
                    dynamic_block_key = blocked_target.lower()

                snooze_remaining_sec = repo.is_target_snoozed(
                    uid,
                    blocked_target=blocked_target,
                    domain=clean_domain,
                    app_name=clean_app,
                    yt_video_id=str(yt_info.get("video_id") or ""),
                    now_utc=now_utc,
                )
                if snooze_remaining_sec > 0:
                    should_block = False

        if should_block and uid in repo.focustime_by_user:
            repo.focustime_by_user[uid]["blocked_attempts"] = (
                int(repo.focustime_by_user[uid].get("blocked_attempts", 0)) + 1
            )
            ft_state["blocked_attempts"] = repo.focustime_by_user[uid]["blocked_attempts"]

        repo.last_heartbeat_meta[uid] = {
            "seen_at": now_utc,
            "is_idle": is_idle,
            "idle_seconds": round(float(hb.idle_seconds), 1),
            "source": hb.source,
            "os_platform": effective_os,
            "app_name": clean_app,
            "domain": clean_domain,
            "title": clean_title,
            "category": category,
            "productivity_level": prod_level,
        }

        if is_idle:
            repo.finalize_open_session(uid)
            return {
                "status": "idle",
                "user_id": uid,
                "is_idle": True,
                "productivity_level": prod_level,
                "category": category,
                "trigger_permission_prompt": trigger_prompt,
                "permission_settings_uri": trigger_settings_uri,
                "focustime": {**ft_state, "should_block": False},
            }

        sig = (clean_app.lower(), clean_domain, clean_title.lower())
        open_sess = repo.open_sessions.get(uid)

        if open_sess is not None:
            gap_sec = (now_utc - open_sess["last_seen_dt"]).total_seconds()
            if open_sess["sig"] == sig and 0.0 <= gap_sec < 15.0:
                delta_sec = max(0.5, gap_sec) if gap_sec > 0.0 else 1.0
                open_sess["end_dt"] = now_utc
                open_sess["last_seen_dt"] = now_utc
                open_sess["duration_sec"] += delta_sec
                open_sess["source"] = hb.source
                if effective_os:
                    open_sess["os_platform"] = effective_os
                open_sess["category"] = category
                open_sess["productivity_level"] = prod_level
                return {
                    "status": "merged_active",
                    "user_id": uid,
                    "is_idle": False,
                    "streak_sec": round(open_sess["duration_sec"], 1),
                    "productivity_level": prod_level,
                    "level_label": LEVEL_LABELS[prod_level],
                    "category": category,
                    "classification_source": cls_info.get("source", "rule_based"),
                    "classification_reason": cls_reason,
                    "trigger_permission_prompt": trigger_prompt,
                    "permission_settings_uri": trigger_settings_uri,
                    "focustime": {
                        **ft_state,
                        "should_block": should_block,
                        "blocked_target": blocked_target,
                        "dynamic_block_key": dynamic_block_key,
                        "snooze_remaining_sec": snooze_remaining_sec,
                    },
                }

            prev_sig = open_sess["sig"]
            prev_lvl = int(open_sess["productivity_level"])
            repo.finalize_open_session(uid)
            if prev_sig != sig:
                repo.context_switches[uid] = repo.context_switches.get(uid, 0) + 1
                if prev_lvl >= 0 and prod_level < 0:
                    repo.distraction_shifts[uid] = repo.distraction_shifts.get(uid, 0) + 1
                if is_comm:
                    repo.comm_shifts[uid] = repo.comm_shifts.get(uid, 0) + 1

        initial_slice = 2.0
        start_dt = now_utc - timedelta(seconds=initial_slice)
        idem = hashlib.sha256(
            f"live|{uid}|{start_dt.isoformat()}|{clean_app}|{clean_domain}|{clean_title}".encode("utf-8")
        ).hexdigest()[:32]

        repo.open_sessions[uid] = {
            "idempotency_key": idem,
            "sig": sig,
            "source": hb.source,
            "os_platform": effective_os,
            "app_name": clean_app,
            "domain": clean_domain,
            "title": clean_title,
            "url": clean_url,
            "category": category,
            "productivity_level": prod_level,
            "start_dt": start_dt,
            "end_dt": now_utc,
            "last_seen_dt": now_utc,
            "duration_sec": initial_slice,
        }

        today_summary_for_ai = {
            "productivity_pulse": 75.0 if prod_level > 0 else 40.0,
            "focus_work_sec": sum(
                float(e.get("duration_sec", 0.0))
                for e in repo.events_by_key.values()
                if e.get("user_id") == uid and int(e.get("productivity_level", 0)) > 0
            ),
            "distracting_sec": sum(
                float(e.get("duration_sec", 0.0))
                for e in repo.events_by_key.values()
                if e.get("user_id") == uid and int(e.get("productivity_level", 0)) < 0
            ),
            "distraction_shifts_per_hour": float(repo.distraction_shifts.get(uid, 0)),
        }

    _schedule_live_ai_suggestion(
        user_id=uid,
        current_activity={
            "is_tracking": True,
            "is_idle": False,
            "source": hb.source,
            "os_platform": effective_os,
            "app_name": clean_app,
            "domain": clean_domain,
            "title": clean_title,
            "category": category,
            "productivity_level": prod_level,
            "streak_sec": initial_slice,
        },
        today_summary=today_summary_for_ai,
        focustime=ft_state,
    )

    return {
        "status": "started_active",
        "user_id": uid,
        "is_idle": False,
        "streak_sec": initial_slice,
        "productivity_level": prod_level,
        "level_label": LEVEL_LABELS[prod_level],
        "category": category,
        "classification_source": cls_info.get("source", "rule_based"),
        "classification_reason": cls_reason,
        "trigger_permission_prompt": trigger_prompt,
        "permission_settings_uri": trigger_settings_uri,
        "focustime": {
            **ft_state,
            "should_block": should_block,
            "blocked_target": blocked_target,
            "dynamic_block_key": dynamic_block_key,
            "snooze_remaining_sec": snooze_remaining_sec,
        },
    }


def _build_live_status_payload(user_id: str, goal_hours: float, schedule_ai: bool = True) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(DEFAULT_TZ)
    today_local = now_local.date()

    with repo.lock_for_user(user_id):
        repo.ensure_daily_shift_window(user_id, today_local.isoformat())
        open_sess = repo.open_sessions.get(user_id)
        if open_sess and (now_utc - open_sess["last_seen_dt"]).total_seconds() >= 30.0:
            repo.finalize_open_session(user_id)
            open_sess = None

        user_all_events: list[dict[str, Any]] = []
        today_events: list[dict[str, Any]] = []
        for ev in list(repo.events_by_key.values()):
            if ev["user_id"] != user_id:
                continue
            ev_copy = dict(ev)
            user_all_events.append(ev_copy)
            try:
                ev_dt = datetime.fromisoformat(ev["start_time"].replace("Z", "+00:00")).astimezone(DEFAULT_TZ)
                if ev_dt.date() == today_local:
                    today_events.append(ev_copy)
            except ValueError:
                continue

        if open_sess is not None:
            open_ev = {
                "idempotency_key": open_sess["idempotency_key"],
                "user_id": user_id,
                "source": open_sess["source"],
                "app_name": open_sess["app_name"],
                "domain": open_sess["domain"],
                "title": open_sess["title"],
                "category": open_sess["category"],
                "productivity_level": open_sess["productivity_level"],
                "start_time": open_sess["start_dt"].isoformat(),
                "end_time": open_sess["end_dt"].isoformat(),
                "duration_sec": round(float(open_sess["duration_sec"]), 2),
                "tab_switches": 0,
            }
            user_all_events.append(open_ev)
            today_events.append(open_ev)

        pulse_info = calculate_productivity_pulse(today_events)
        switches = repo.context_switches.get(user_id, 0) + sum(int(e.get("tab_switches", 0)) for e in today_events)

        active_hours_denom = max(pulse_info["total_active_sec"] / 3600.0, 0.25)
        d_shifts_hr = round(repo.distraction_shifts.get(user_id, 0) / active_hours_denom, 2)
        c_shifts_hr = round(repo.comm_shifts.get(user_id, 0) / active_hours_denom, 2)

        prod_events = [e for e in today_events if int(e.get("productivity_level", 0)) > 0]
        focus_sessions_completed = sum(1 for e in prod_events if float(e.get("duration_sec", 0.0)) >= 300.0)

        focus_work_hours = pulse_info["focus_work_sec"] / 3600.0
        distracting_hours = pulse_info["distracting_sec"] / 3600.0
        avg_info = compute_real_avg_session_min(today_events)
        avg_sess_min = avg_info["avg_session_min"]

        tz_name = getattr(DEFAULT_TZ, "key", "Asia/Ho_Chi_Minh") or "Asia/Ho_Chi_Minh"
        pace_info = compute_adaptive_goal_pace(
            now_local=now_local,
            focus_work_hours=focus_work_hours,
            goal_hours=goal_hours,
            historical_events=user_all_events,
            tz_name=tz_name,
        )
        goal_pace_message = pace_info["goal_pace_message"]

        fscore = calculate_focus_score(
            study_hours=focus_work_hours,
            study_goal_hours=goal_hours,
            avg_session_min=avg_sess_min,
            social_media_hours=distracting_hours,
            tab_switches=switches,
            completed_goals=1 if focus_work_hours >= goal_hours else 0,
            total_goals=1,
        )

        grouped: dict[tuple[str, str, str, int], float] = {}
        for ev in today_events:
            dur = float(ev.get("duration_sec", 0.0))
            if dur <= 0:
                continue
            label = str(ev.get("domain") or ev.get("app_name") or ev.get("title") or "Unknown")
            app_n = str(ev.get("app_name") or "Web")
            cat_n = str(ev.get("category") or "Other")
            lvl = int(ev.get("productivity_level", 0))
            key = (label, app_n, cat_n, lvl)
            grouped[key] = grouped.get(key, 0.0) + dur

        total_sec = max(pulse_info["total_active_sec"], 1.0)
        top_activities = [
            {
                "name": k[0],
                "app_name": k[1],
                "category": k[2],
                "productivity_level": k[3],
                "level_label": LEVEL_LABELS[k[3]],
                "duration_sec": round(sec, 1),
                "share_pct": round((sec / total_sec) * 100.0, 1),
            }
            for k, sec in sorted(grouped.items(), key=lambda item: item[1], reverse=True)[:15]
        ]

        hourly_buckets = aggregate_hourly_buckets_for_date(
            user_all_events,
            target_date=today_local,
            tz_name=tz_name,
        )
        ctx_flow = extract_context_transitions(today_events, tz_name=tz_name)

        perms = dict(repo.permissions_by_user.get(user_id, {}))
        hb_meta = repo.last_heartbeat_meta.get(user_id)
        if open_sess is not None:
            seen_ago = round(max(0.0, (now_utc - open_sess["last_seen_dt"]).total_seconds()), 1)
            lvl = int(open_sess["productivity_level"])
            sess_os = (
                str(open_sess.get("os_platform") or "")
                or str((hb_meta or {}).get("os_platform") or "")
                or _resolve_os_platform("", str(open_sess["source"]))
            )
            current_activity = {
                "is_tracking": True,
                "is_idle": False,
                "idle_seconds": hb_meta["idle_seconds"] if hb_meta else 0.0,
                "source": open_sess["source"],
                "os_platform": sess_os,
                "app_name": open_sess["app_name"],
                "domain": open_sess["domain"],
                "title": open_sess["title"],
                "category": open_sess["category"],
                "productivity_level": lvl,
                "level_label": LEVEL_LABELS[lvl],
                "streak_sec": round(float(open_sess["duration_sec"]), 1),
                "last_seen_sec_ago": seen_ago,
            }
        elif hb_meta is not None and (now_utc - hb_meta["seen_at"]).total_seconds() < 30.0:
            seen_ago = round(max(0.0, (now_utc - hb_meta["seen_at"]).total_seconds()), 1)
            lvl = int(hb_meta["productivity_level"])
            meta_os = str(hb_meta.get("os_platform") or "") or _resolve_os_platform("", str(hb_meta["source"]))
            current_activity = {
                "is_tracking": True,
                "is_idle": bool(hb_meta["is_idle"]),
                "idle_seconds": hb_meta["idle_seconds"],
                "source": hb_meta["source"],
                "os_platform": meta_os,
                "app_name": hb_meta["app_name"],
                "domain": hb_meta["domain"],
                "title": hb_meta["title"],
                "category": hb_meta["category"],
                "productivity_level": lvl,
                "level_label": LEVEL_LABELS[lvl],
                "streak_sec": 0.0,
                "last_seen_sec_ago": seen_ago,
            }
        else:
            current_activity = {
                "is_tracking": False,
                "is_idle": False,
                "idle_seconds": 0.0,
                "source": "none",
                "os_platform": str(perms.get("os_platform") or ""),
                "app_name": "",
                "domain": "",
                "title": "",
                "category": "Neutral",
                "productivity_level": 0,
                "level_label": LEVEL_LABELS[0],
                "streak_sec": 0.0,
                "last_seen_sec_ago": None,
            }

        today_payload = {
            "productivity_pulse": pulse_info["pulse_score"],
            "pulse_band": pulse_info["pulse_band"],
            "focus_score": fscore.total_score,
            "focus_band": fscore.band_label,
            "goal_pace_message": goal_pace_message,
            "goal_pace_detail": pace_info["goal_pace_detail"],
            "avg_session_min": avg_sess_min,
            "longest_session_min": avg_info["longest_session_min"],
            "total_active_sec": pulse_info["total_active_sec"],
            "focus_work_sec": pulse_info["focus_work_sec"],
            "neutral_sec": pulse_info["neutral_sec"],
            "distracting_sec": pulse_info["distracting_sec"],
            "distraction_shifts_per_hour": d_shifts_hr,
            "comm_shifts_per_hour": c_shifts_hr,
            "focus_sessions_completed": focus_sessions_completed,
            "five_level_breakdown": {
                "level_plus_2_sec": pulse_info["level_plus_2_sec"],
                "level_plus_1_sec": pulse_info["level_plus_1_sec"],
                "level_0_sec": pulse_info["level_0_sec"],
                "level_minus_1_sec": pulse_info["level_minus_1_sec"],
                "level_minus_2_sec": pulse_info["level_minus_2_sec"],
            },
            "top_activities": top_activities,
            "hourly_buckets": hourly_buckets,
            "context_transitions": ctx_flow["transitions"],
            "timeline_segments": ctx_flow["timeline_segments"],
            "context_switches": switches,
        }
        ft_now = repo.get_focustime_state(user_id, now_utc)
        pending_p = bool(repo.pending_permission_prompt.get(user_id, False))
        pending_pane = repo.pending_permission_pane.get(user_id, "") if pending_p else ""
        rules_copy = dict(repo.rule_overrides.get(user_id, {}))
        status_os = (
            str(perms.get("os_platform") or "")
            or str((hb_meta or {}).get("os_platform") or "")
            or _resolve_os_platform("", str(current_activity.get("source") or ""))
        )

    live_nudge = (
        _schedule_live_ai_suggestion(
            user_id=user_id,
            current_activity=current_activity,
            today_summary=today_payload,
            focustime=ft_now,
        )
        if schedule_ai
        else {}
    )

    return {
        "user_id": user_id,
        "current_activity": current_activity,
        "today": today_payload,
        "focustime": ft_now,
        "live_ai_suggestion": live_nudge,
        "ai_quota": repo.get_ai_quota_status(user_id, feature="live_nudge"),
        "permissions": {
            "os_platform": status_os,
            "ax_trusted": perms.get("ax_trusted"),
            "uia_available": perms.get("uia_available"),
            "automation_status": perms.get("automation_status", "unknown"),
            "pending_prompt": pending_p,
            "settings_uri": _windows_settings_uri_for_pane(pending_pane) if pending_p else "",
        },
        "rule_overrides": rules_copy,
    }


@app.get("/api/v1/live/status")
def get_live_rescuetime_status(
    request: Request,
    user_id: str = Query(default="local_user"),
    goal_hours: float = Query(default=4.0, gt=0.0, le=16.0),
) -> dict[str, Any]:
    """Return Live Now activity, Productivity Pulse, Daily Review shift rates, FocusTime & AI quota."""
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    return _build_live_status_payload(user_id=uid, goal_hours=goal_hours)


@app.post("/api/v1/ai/refresh-live-suggestion")
def refresh_live_ai_suggestion(
    req: RefreshLiveSuggestionRequest,
    request: Request,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Force an immediate synchronous refresh of `live_ai_suggestion` respecting per-user OpenAI quota."""
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)

    snapshot = _build_live_status_payload(user_id=uid, goal_hours=req.goal_hours, schedule_ai=False)
    custom_key = (x_openai_api_key or "").strip() or None
    custom_supplied = bool(custom_key)
    quota_ok = repo.can_use_server_openai(uid, feature="live_nudge", custom_key_supplied=custom_supplied)

    if custom_supplied:
        coach = OpenAIStudyCoach(api_key=custom_key)
    elif quota_ok:
        coach = OpenAIStudyCoach()
    else:
        coach = OpenAIStudyCoach(api_key="")

    fresh = coach.generate_live_nudge(
        current_activity=snapshot["current_activity"],
        today_summary=snapshot["today"],
        focustime=snapshot["focustime"],
        force_refresh=True,
    )
    if coach.last_used_remote_call:
        repo.record_server_openai_call(uid, feature="live_nudge", custom_key_supplied=custom_supplied)
        _flush_user_best_effort(uid)

    cur = snapshot["current_activity"]
    ctx_key = (
        f"{cur.get('os_platform', '')}|"
        f"{cur.get('app_name', '')}|"
        f"{cur.get('domain', '')}|"
        f"{cur.get('productivity_level', 0)}"
    )
    repo.live_ai_suggestions[uid] = {
        **fresh,
        "context_key": ctx_key,
        "mono_ts": time.monotonic(),
    }
    return {
        "status": "refreshed",
        "quota_exceeded": bool(not quota_ok and not custom_supplied),
        "ai_quota": repo.get_ai_quota_status(uid, feature="live_nudge"),
        "live_ai_suggestion": fresh,
    }


@app.post("/api/v1/macos/request-permissions")
def request_macos_permissions(req: MacOSPermissionTriggerRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    repo.pending_permission_prompt[uid] = True
    opened_settings = False

    hb_meta = repo.last_heartbeat_meta.get(uid)
    native_app_recent = bool(
        hb_meta
        and hb_meta.get("source") == "macos_native_app"
        and (datetime.now(timezone.utc) - hb_meta["seen_at"]).total_seconds() < 10.0
    )

    if req.open_settings_immediately and sys.platform == "darwin" and not native_app_recent:
        try:
            subprocess.Popen(
                [
                    "/usr/bin/open",
                    "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            opened_settings = True
        except OSError:
            opened_settings = False

    return {
        "status": "queued",
        "user_id": uid,
        "native_app_polling": native_app_recent,
        "opened_settings_fallback": opened_settings,
    }


_WINDOWS_SETTINGS_PANE_MAP: dict[str, str] = {
    "": "ms-settings:privacy-appdiagnostics",
    "appdiagnostics": "ms-settings:privacy-appdiagnostics",
    "privacy-appdiagnostics": "ms-settings:privacy-appdiagnostics",
    "taskbar": "ms-settings:taskbar",
    "startupapps": "ms-settings:startupapps",
    "startup": "ms-settings:startupapps",
    "privacy": "ms-settings:privacy",
}


def _windows_settings_uri_for_pane(pane: str) -> str:
    clean = pane.strip().lower().removeprefix("ms-settings:")
    return _WINDOWS_SETTINGS_PANE_MAP.get(clean, "ms-settings:privacy-appdiagnostics")


@app.post("/api/v1/desktop/request-permissions")
def request_desktop_permissions(req: DesktopPermissionTriggerRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    win_uri = _windows_settings_uri_for_pane(req.target_pane)
    with repo.lock_for_user(uid):
        repo.pending_permission_prompt[uid] = True
        repo.pending_permission_pane[uid] = req.target_pane.strip().lower()
        hb_meta = dict(repo.last_heartbeat_meta.get(uid) or {})
        perms = dict(repo.permissions_by_user.get(uid) or {})

    resolved_os = (
        _resolve_os_platform(req.os_platform)
        or _resolve_os_platform(
            str(hb_meta.get("os_platform") or perms.get("os_platform") or ""),
            str(hb_meta.get("source") or ""),
        )
        or _resolve_os_platform("", "", fallback_to_host=True)
    )

    seen_at = hb_meta.get("seen_at")
    native_app_recent = bool(
        isinstance(seen_at, datetime)
        and hb_meta.get("source") in {"macos_native_app", "windows_native_app"}
        and (datetime.now(timezone.utc) - seen_at).total_seconds() < 10.0
    )

    opened_settings = False
    if req.open_settings_immediately and not native_app_recent:
        try:
            if resolved_os == "windows" and sys.platform == "win32":
                subprocess.Popen(
                    ["explorer.exe", win_uri],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                opened_settings = True
            elif resolved_os == "macos" and sys.platform == "darwin":
                subprocess.Popen(
                    [
                        "/usr/bin/open",
                        "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                opened_settings = True
        except OSError:
            opened_settings = False

    return {
        "status": "queued",
        "user_id": uid,
        "os_platform": resolved_os,
        "settings_uri": win_uri if resolved_os == "windows" else "",
        "native_app_polling": native_app_recent,
        "opened_settings_fallback": opened_settings,
    }


@app.post("/api/v1/focustime/start")
def start_focustime(req: FocusTimeStartRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    now_utc = datetime.now(timezone.utc)
    domains = [
        d.strip().lower().lstrip("www.")
        for d in (req.blocked_domains or DEFAULT_BLOCKED_DOMAINS)
        if d.strip()
    ]
    with repo.lock_for_user(uid):
        prev_attempts = int(repo.focustime_by_user.get(uid, {}).get("blocked_attempts", 0))
        repo.focustime_by_user[uid] = {
            "is_active": True,
            "target_minutes": req.target_minutes,
            "block_level": req.block_level,
            "blocked_attempts": prev_attempts,
            "started_at": now_utc,
            "ends_at": now_utc + timedelta(minutes=req.target_minutes),
            "blocked_domains": domains,
        }
        res = repo.get_focustime_state(uid, now_utc)
    _flush_user_best_effort(uid)
    return res


@app.post("/api/v1/focustime/record-block")
def record_focustime_block(req: FocusTimeRecordBlockRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    with repo.lock_for_user(uid):
        ft = repo.focustime_by_user.get(uid)
        if ft is not None:
            ft["blocked_attempts"] = int(ft.get("blocked_attempts", 0)) + 1
        state = repo.get_focustime_state(uid)
    return {
        "status": "recorded",
        "user_id": uid,
        "blocked_target": sanitize_text(req.blocked_target),
        "focustime": state,
    }


@app.post("/api/v1/ai/classify-youtube")
def classify_youtube_link_endpoint(
    req: YouTubeClassifyRequest,
    request: Request,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """
    Inspect a YouTube URL using URL parsing + YouTube oEmbed metadata + OpenAI (`gpt-4o-mini`)
    to decide whether Hyper Focus should ALLOW (study/coding/neutral) or BLOCK (gaming/entertainment).
    """
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)

    clean_url = sanitize_url(req.url) or sanitize_text(req.url).strip()
    clean_title = sanitize_text(req.window_title).strip()
    if not clean_url:
        raise HTTPException(status_code=400, detail="url must not be empty")

    custom_key = (x_openai_api_key or "").strip() or None
    custom_supplied = bool(custom_key)
    quota_ok = repo.can_use_server_openai(uid, feature="youtube_classify", custom_key_supplied=custom_supplied)

    if custom_supplied:
        coach = OpenAIStudyCoach(api_key=custom_key)
    elif quota_ok:
        coach = OpenAIStudyCoach()
    else:
        coach = OpenAIStudyCoach(api_key="")

    verdict = coach.classify_youtube_url(
        url=clean_url,
        window_title=clean_title,
        custom_overrides=repo.rule_overrides.get(uid, {}),
        allow_remote=bool(custom_supplied or quota_ok),
        allow_oembed=("pytest" not in sys.modules),
        prefer_ai=req.prefer_ai,
    )
    if coach.last_used_remote_call:
        repo.record_server_openai_call(uid, feature="youtube_classify", custom_key_supplied=custom_supplied)
        _flush_user_best_effort(uid)

    return {
        "user_id": uid,
        **verdict,
        "quota_exceeded": bool(not quota_ok and not custom_supplied),
        "ai_quota": repo.get_ai_quota_status(uid, feature="youtube_classify"),
    }


@app.post("/api/v1/focustime/blocklist")
def add_custom_focustime_blocklist(req: FocusTimeBlocklistAddRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    raw = sanitize_text(req.target_app_or_domain).strip()
    if not raw:
        raise HTTPException(status_code=400, detail="target_app_or_domain must not be empty")

    yt_parsed = parse_youtube_link(url=raw)
    effective_target = raw

    with repo.lock_for_user(uid):
        user_rules = repo.rule_overrides.setdefault(uid, {})
        unblocked = repo.unblocked_defaults.setdefault(uid, [])
        if yt_parsed["is_youtube"]:
            doms = repo.custom_blocked_domains.setdefault(uid, [])
            if yt_parsed["video_id"]:
                effective_target = f"youtube.com/watch?v={yt_parsed['video_id']}"
                if effective_target not in doms:
                    doms.append(effective_target)
                user_rules[yt_parsed["video_id"].lower()] = {
                    "productivity_level": -2,
                    "category": "Entertainment",
                }
            elif yt_parsed["is_gaming_subdomain"]:
                effective_target = "gaming.youtube.com"
                if effective_target not in doms:
                    doms.append(effective_target)
                user_rules["gaming.youtube.com"] = {
                    "productivity_level": -2,
                    "category": "Entertainment",
                }
            else:
                # Keep YouTube study videos accessible; block Shorts explicitly instead of blanket youtube.com
                effective_target = "youtube.com/shorts"
                if effective_target not in doms:
                    doms.append(effective_target)
        elif "." in raw and " " not in raw:
            clean_dom = raw.lower().removeprefix("www.")
            effective_target = clean_dom
            doms = repo.custom_blocked_domains.setdefault(uid, [])
            if clean_dom not in doms:
                doms.append(clean_dom)
            user_rules[clean_dom] = {"productivity_level": -2, "category": "Entertainment"}
            unblocked[:] = [u for u in unblocked if u.lower() != clean_dom]
            ft_user = repo.focustime_by_user.get(uid)
            if ft_user and clean_dom not in ft_user.get("blocked_domains", []):
                ft_user.setdefault("blocked_domains", []).append(clean_dom)
        else:
            apps = repo.custom_blocked_apps.setdefault(uid, [])
            if raw not in apps:
                apps.append(raw)
            user_rules[raw.lower()] = {"productivity_level": -2, "category": "Entertainment"}
            unblocked[:] = [u for u in unblocked if u.lower() != raw.lower()]

        state = repo.get_focustime_state(uid)

    _flush_user_best_effort(uid)
    return {
        "status": "added",
        "user_id": uid,
        "target": effective_target,
        "focustime": state,
    }


def _remove_focustime_blocklist_item(uid: str, target_raw: str) -> dict[str, Any]:
    raw = sanitize_text(target_raw).strip()
    if not raw:
        raise HTTPException(status_code=400, detail="target_app_or_domain must not be empty")
    yt_parsed = parse_youtube_link(url=raw)
    low_clean = raw.lower().removeprefix("www.")
    vid_low = yt_parsed["video_id"].lower() if yt_parsed["video_id"] else ""

    with repo.lock_for_user(uid):
        doms = repo.custom_blocked_domains.get(uid, [])
        repo.custom_blocked_domains[uid] = [
            d
            for d in doms
            if d.lower() != low_clean
            and (not vid_low or vid_low not in d.lower())
        ]
        apps = repo.custom_blocked_apps.get(uid, [])
        repo.custom_blocked_apps[uid] = [a for a in apps if a.lower() != raw.lower()]

        ft_user = repo.focustime_by_user.get(uid)
        if ft_user and isinstance(ft_user.get("blocked_domains"), list):
            ft_user["blocked_domains"] = [
                d for d in ft_user["blocked_domains"] if d.lower() != low_clean
            ]

        user_rules = repo.rule_overrides.get(uid, {})
        for k in list(user_rules.keys()):
            if k in {low_clean, raw.lower(), vid_low} and int(user_rules[k].get("productivity_level", 0)) < 0:
                user_rules.pop(k, None)

        default_dom_set = {d.lower() for d in DEFAULT_BLOCKED_DOMAINS}
        default_app_set = {a.lower() for a in DEFAULT_BLOCKED_APPS}
        if low_clean in default_dom_set or raw.lower() in default_app_set:
            unblocked = repo.unblocked_defaults.setdefault(uid, [])
            canonical = low_clean if low_clean in default_dom_set else raw
            if all(u.lower() != canonical.lower() for u in unblocked):
                unblocked.append(canonical)

        state = repo.get_focustime_state(uid)

    _flush_user_best_effort(uid)
    return {
        "status": "removed",
        "user_id": uid,
        "target": raw,
        "focustime": state,
    }


@app.post("/api/v1/focustime/blocklist/remove")
def remove_focustime_blocklist_post(req: FocusTimeBlocklistRemoveRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    return _remove_focustime_blocklist_item(uid, req.target_app_or_domain)


@app.delete("/api/v1/focustime/blocklist")
def remove_focustime_blocklist_delete(
    request: Request,
    target_app_or_domain: str = Query(..., min_length=1, max_length=512),
    user_id: str = Query(default="local_user"),
) -> dict[str, Any]:
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    return _remove_focustime_blocklist_item(uid, target_app_or_domain)


@app.post("/api/v1/focustime/snooze")
def snooze_focustime_target(req: FocusTimeSnoozeRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    now_utc = datetime.now(timezone.utc)
    key = repo._normalize_target_key(req.target)
    if not key:
        raise HTTPException(status_code=400, detail="target must not be empty")
    expires_at = now_utc + timedelta(seconds=req.duration_sec)
    with repo.lock_for_user(uid):
        repo.snoozed_targets.setdefault(uid, {})[key] = expires_at
        state = repo.get_focustime_state(uid, now_utc=now_utc)
    return {
        "status": "snoozed",
        "user_id": uid,
        "target": sanitize_text(req.target),
        "snooze_key": key,
        "duration_sec": req.duration_sec,
        "snoozed_until": expires_at.isoformat(),
        "focustime": state,
    }


@app.get("/api/v1/focustime/rules")
def get_focustime_rules(request: Request, user_id: str = Query(default="local_user")) -> dict[str, Any]:
    """Canonical Backend Rule Pack so desktop clients sync from one authoritative source."""
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    with repo.lock_for_user(uid):
        ft_state = repo.get_focustime_state(uid)
        overrides = dict(repo.rule_overrides.get(uid, {}))
    return {
        "user_id": uid,
        "blocked_domains": ft_state["blocked_domains"],
        "blocked_apps": ft_state["blocked_apps"],
        "custom_blocked_domains": ft_state["custom_blocked_domains"],
        "custom_blocked_apps": ft_state["custom_blocked_apps"],
        "unblocked_defaults": ft_state["unblocked_defaults"],
        "level2_comm_domains": ft_state["level2_comm_domains"],
        "level2_comm_apps": ft_state["level2_comm_apps"],
        "snoozed_targets": ft_state["snoozed_targets"],
        "rule_overrides": overrides,
    }


@app.post("/api/v1/focustime/stop")
def stop_focustime(req: FocusTimeStopRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    with repo.lock_for_user(uid):
        if uid in repo.focustime_by_user:
            repo.focustime_by_user[uid]["is_active"] = False
        state = repo.get_focustime_state(uid)
    _flush_user_best_effort(uid)
    return state


@app.post("/api/v1/rules/override")
def set_rule_override(req: RuleOverrideRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    raw_pat = sanitize_text(req.pattern).strip()
    yt_pat = parse_youtube_link(url=raw_pat)
    pat = (
        yt_pat["video_id"].lower()
        if (yt_pat["is_youtube"] and yt_pat["video_id"])
        else raw_pat.lower()
    )
    if not pat:
        raise HTTPException(status_code=400, detail="pattern must not be empty")

    with repo.lock_for_user(uid):
        user_rules = repo.rule_overrides.setdefault(uid, {})
        user_rules[pat] = {
            "productivity_level": req.productivity_level,
            "category": req.category,
        }

        for ev in repo.events_by_key.values():
            if ev["user_id"] == uid:
                hay = f"{ev.get('app_name', '')} {ev.get('domain', '')} {ev.get('title', '')} {ev.get('url', '')}".lower()
                if pat in hay:
                    ev["productivity_level"] = req.productivity_level
                    ev["category"] = req.category

        open_sess = repo.open_sessions.get(uid)
        if open_sess:
            hay = f"{open_sess['app_name']} {open_sess['domain']} {open_sess['title']} {open_sess.get('url', '')}".lower()
            if pat in hay:
                open_sess["productivity_level"] = req.productivity_level
                open_sess["category"] = req.category

    _flush_user_best_effort(uid)
    return {
        "status": "updated",
        "user_id": uid,
        "pattern": pat,
        "productivity_level": req.productivity_level,
        "level_label": LEVEL_LABELS[req.productivity_level],
        "category": req.category,
    }


@app.post("/api/v1/rules/override/remove")
def remove_rule_override_post(req: RuleOverrideRemoveRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    pat = sanitize_text(req.pattern).strip().lower().removeprefix("www.")
    if not pat:
        raise HTTPException(status_code=400, detail="pattern must not be empty")
    with repo.lock_for_user(uid):
        user_rules = repo.rule_overrides.get(uid, {})
        removed = user_rules.pop(pat, None)
    _flush_user_best_effort(uid)
    return {
        "status": "removed" if removed is not None else "not_found",
        "user_id": uid,
        "pattern": pat,
    }


@app.delete("/api/v1/rules/override")
def remove_rule_override_delete(
    request: Request,
    pattern: str = Query(..., min_length=1, max_length=512),
    user_id: str = Query(default="local_user"),
) -> dict[str, Any]:
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    pat = sanitize_text(pattern).strip().lower().removeprefix("www.")
    with repo.lock_for_user(uid):
        user_rules = repo.rule_overrides.get(uid, {})
        removed = user_rules.pop(pat, None)
    _flush_user_best_effort(uid)
    return {
        "status": "removed" if removed is not None else "not_found",
        "user_id": uid,
        "pattern": pat,
    }


@app.post("/api/v1/events/ingest", response_model=BatchEventIngestResponse)
def ingest_web_events(batch: BatchEventIngestRequest, request: Request) -> BatchEventIngestResponse:
    auth = _auth_for(request)
    accepted = 0
    duplicates = 0
    excluded = 0
    touched_users: set[str] = set()

    for item in batch.events:
        uid = resolve_effective_user_id(item.user_id, auth)
        repo.ensure_user_loaded(uid, persistence_store)

        if is_excluded_web_source(item.title, item.url, item.app_name):
            excluded += 1
            continue
        if item.idempotency_key in repo.events_by_key:
            duplicates += 1
            continue

        clean_title = sanitize_text(item.title)
        clean_item_url = sanitize_url(item.url)
        if item.productivity_level is not None:
            lvl = item.productivity_level
        else:
            lvl = int(
                classify_rescuetime_activity(
                    app_name=item.app_name,
                    domain=item.domain,
                    title=clean_title,
                    custom_overrides=repo.rule_overrides.get(uid, {}),
                    url=clean_item_url,
                )["productivity_level"]
            )

        repo.events_by_key[item.idempotency_key] = {
            "idempotency_key": item.idempotency_key,
            "user_id": uid,
            "source": item.source,
            "app_name": sanitize_text(item.app_name),
            "domain": sanitize_text(item.domain).lower(),
            "title": clean_title,
            "category": item.category,
            "productivity_level": lvl,
            "url": sanitize_url(item.url),
            "start_time": _ensure_utc(item.start_time).isoformat(),
            "end_time": _ensure_utc(item.end_time).isoformat(),
            "duration_sec": item.duration_sec,
            "hidden_duration_sec": item.hidden_duration_sec,
            "tab_switches": item.tab_switches,
            "is_passive_reading": item.is_passive_reading,
        }
        accepted += 1
        touched_users.add(uid)

    for uid in touched_users:
        _flush_user_best_effort(uid)

    return BatchEventIngestResponse(
        accepted=accepted,
        duplicates_skipped=duplicates,
        excluded_privacy_skipped=excluded,
    )


@app.post("/api/v1/feedback")
def submit_classification_feedback(payload: FeedbackRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(payload.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    entry = {
        "user_id": uid,
        "pattern_text": sanitize_text(payload.pattern_text),
        "predicted_category": payload.predicted_category,
        "corrected_category": payload.corrected_category,
        "productivity_level": payload.productivity_level,
    }
    with repo.lock_for_user(uid):
        repo.feedback.append(entry)
        cnt = sum(1 for f in repo.feedback if f.get("user_id") == uid)
    _flush_user_best_effort(uid)
    return {"status": "recorded", "user_id": uid, "feedback_count": cnt}


@app.post("/api/v1/goals")
def upsert_user_goal(payload: UserGoalRequest, request: Request) -> dict[str, Any]:
    uid = resolve_effective_user_id(payload.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    goal = {
        "user_id": uid,
        "title": sanitize_text(payload.title),
        "target_study_hours": payload.target_study_hours,
        "is_completed": payload.is_completed,
    }
    with repo.lock_for_user(uid):
        repo.goals.append(goal)
    _flush_user_best_effort(uid)
    return {"status": "saved", "goal": goal}


@app.get("/api/v1/goals")
def list_user_goals(request: Request, user_id: str = Query(default="local_user")) -> dict[str, Any]:
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    return {"user_id": uid, "goals": [g for g in repo.goals if g["user_id"] == uid]}


@app.get("/api/v1/analytics/daily")
def get_daily_analytics(
    request: Request,
    user_id: str = Query(default="local_user"),
    target_date: str | None = Query(default=None, alias="date"),
) -> dict[str, Any]:
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    day_str = target_date or date.today().isoformat()

    if persistence_store is not None:
        try:
            day_obj = date.fromisoformat(day_str)
            day_start = datetime.combine(day_obj, datetime.min.time(), tzinfo=DEFAULT_TZ).astimezone(timezone.utc)
            day_end = (datetime.combine(day_obj, datetime.min.time(), tzinfo=DEFAULT_TZ) + timedelta(days=1)).astimezone(timezone.utc)
            user_events = persistence_store.fetch_user_events(
                uid,
                start_iso=(day_start - timedelta(days=1)).isoformat(),
                end_iso=(day_end + timedelta(days=1)).isoformat(),
            )
            user_events = [e for e in user_events if str(e.get("start_time", "")).startswith(day_str)]
        except Exception:  # noqa: BLE001
            user_events = [
                ev
                for ev in repo.events_by_key.values()
                if ev["user_id"] == uid and ev["start_time"].startswith(day_str)
            ]
    else:
        user_events = [
            ev
            for ev in repo.events_by_key.values()
            if ev["user_id"] == uid and ev["start_time"].startswith(day_str)
        ]

    pulse = calculate_productivity_pulse(user_events)
    tab_switches = sum(int(e.get("tab_switches", 0)) for e in user_events)
    study_hours = pulse["focus_work_sec"] / 3600.0
    avg_sess_min = compute_real_avg_session_min(user_events)["avg_session_min"]

    score = calculate_focus_score(
        study_hours=study_hours,
        study_goal_hours=4.0,
        avg_session_min=avg_sess_min,
        social_media_hours=pulse["distracting_sec"] / 3600.0,
        tab_switches=tab_switches,
    )
    return {
        "user_id": uid,
        "date": day_str,
        "event_count": len(user_events),
        "total_active_sec": pulse["total_active_sec"],
        "productivity_pulse": pulse["pulse_score"],
        "study_hours": round(study_hours, 2),
        "avg_session_min": avg_sess_min,
        "tab_switches": tab_switches,
        "focus_score": score.total_score,
        "focus_band": score.band_label,
    }


@app.get("/api/v1/analytics/trends")
def get_multiday_analytics_trends(
    request: Request,
    user_id: str = Query(default="local_user"),
    days: int = Query(default=14, ge=1, le=90),
    goal_hours: float = Query(default=4.0, gt=0.0, le=16.0),
) -> dict[str, Any]:
    """Return multi-day trend series, chronotype profile, adaptive Goal Pace & context-switch flow."""
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)

    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(DEFAULT_TZ)
    tz_name = getattr(DEFAULT_TZ, "key", "Asia/Ho_Chi_Minh") or "Asia/Ho_Chi_Minh"
    start_utc = (
        datetime.combine(now_local.date(), datetime.min.time(), tzinfo=DEFAULT_TZ) - timedelta(days=days)
    ).astimezone(timezone.utc)

    by_key: dict[str, dict[str, Any]] = {}
    if persistence_store is not None:
        try:
            db_events = persistence_store.fetch_user_events(
                uid,
                start_iso=start_utc.isoformat(),
                end_iso=(now_utc + timedelta(days=1)).isoformat(),
                limit=20000,
            )
            for ev in db_events:
                k = str(ev.get("idempotency_key") or f"{ev.get('start_time')}|{ev.get('title')}")
                by_key[k] = ev
        except Exception:  # noqa: BLE001
            pass

    for k, ev in list(repo.events_by_key.items()):
        if ev.get("user_id") == uid:
            by_key[k] = dict(ev)

    with repo.lock_for_user(uid):
        open_sess = repo.open_sessions.get(uid)
        if open_sess is not None:
            by_key[open_sess["idempotency_key"]] = {
                "idempotency_key": open_sess["idempotency_key"],
                "user_id": uid,
                "source": open_sess["source"],
                "app_name": open_sess["app_name"],
                "domain": open_sess["domain"],
                "title": open_sess["title"],
                "category": open_sess["category"],
                "productivity_level": open_sess["productivity_level"],
                "start_time": open_sess["start_dt"].isoformat(),
                "end_time": open_sess["end_dt"].isoformat(),
                "duration_sec": round(float(open_sess["duration_sec"]), 2),
                "tab_switches": 0,
            }

    all_events = list(by_key.values())
    trend = build_multiday_trend(
        all_events,
        end_date=now_local.date(),
        days=days,
        goal_hours=goal_hours,
        tz_name=tz_name,
    )
    today_focus_hours = trend["daily_series"][-1]["focus_hours"] if trend["daily_series"] else 0.0
    pace_info = compute_adaptive_goal_pace(
        now_local=now_local,
        focus_work_hours=today_focus_hours,
        goal_hours=goal_hours,
        historical_events=all_events,
        tz_name=tz_name,
    )
    ctx_flow = extract_context_transitions(all_events, tz_name=tz_name)
    return {
        "user_id": uid,
        **trend,
        "goal_pace_message": pace_info["goal_pace_message"],
        "goal_pace_detail": pace_info["goal_pace_detail"],
        "chronotype_profile": pace_info["chronotype_profile"],
        "context_transitions": ctx_flow["transitions"],
        "leak_count": ctx_flow["leak_count"],
        "recovery_count": ctx_flow["recovery_count"],
    }


@app.post("/api/v1/ai/insights")
def create_ai_study_insights(
    req: AIInsightsRequest,
    request: Request,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)

    score = calculate_focus_score(
        study_hours=req.study_hours,
        study_goal_hours=req.study_goal_hours,
        avg_session_min=req.avg_session_min,
        social_media_hours=req.social_media_hours,
        tab_switches=req.tab_switches,
    )
    custom_key = (x_openai_api_key or "").strip()
    custom_supplied = bool(custom_key)
    quota_ok = repo.can_use_server_openai(uid, feature="insights", custom_key_supplied=custom_supplied)

    if custom_supplied:
        effective_key = custom_key
    elif quota_ok:
        effective_key = os.getenv("OPENAI_API_KEY", "").strip()
    else:
        effective_key = ""

    insight = generate_non_causal_insights(
        metrics_summary={
            "study_hours": req.study_hours,
            "study_goal_hours": req.study_goal_hours,
            "productivity_pulse": req.productivity_pulse or score.total_score,
            "tab_switches": req.tab_switches,
            "peak_window": req.peak_window,
        },
        focus_breakdown=score.to_dict(),
        sessions=req.sessions,
        api_key=effective_key,
    )
    used_remote = bool(insight.pop("used_remote_call", False))
    if used_remote:
        repo.record_server_openai_call(uid, feature="insights", custom_key_supplied=custom_supplied)
        _flush_user_best_effort(uid)

    return {
        "focus_score": score.to_dict(),
        "insight": insight,
        "quota_exceeded": bool(not quota_ok and not custom_supplied),
        "ai_quota": repo.get_ai_quota_status(uid, feature="insights"),
    }


@app.get("/api/v1/privacy/export")
def export_user_data(request: Request, user_id: str = Query(default="local_user")) -> dict[str, Any]:
    uid = resolve_effective_user_id(user_id, _auth_for(request))
    repo.ensure_user_loaded(uid, persistence_store)
    if persistence_store is not None:
        try:
            events = persistence_store.fetch_user_events(uid, limit=20000)
        except Exception:  # noqa: BLE001
            events = [e for e in repo.events_by_key.values() if e["user_id"] == uid]
    else:
        events = [e for e in repo.events_by_key.values() if e["user_id"] == uid]
    goals = [g for g in repo.goals if g["user_id"] == uid]
    feedback = [f for f in repo.feedback if f["user_id"] == uid]
    return {"user_id": uid, "events": events, "goals": goals, "feedback": feedback}


@app.post("/api/v1/privacy/erase-user-data")
def erase_user_data(req: EraseUserDataRequest, request: Request) -> dict[str, Any]:
    if not req.confirm_erasure:
        raise HTTPException(status_code=400, detail="confirm_erasure must be True")
    uid = resolve_effective_user_id(req.user_id, _auth_for(request))

    with repo.lock_for_user(uid):
        mem_removed = sum(1 for v in repo.events_by_key.values() if v["user_id"] == uid)
        repo._evict_in_memory_user(uid)
        for m in repo.device_tokens_by_hash.values():
            if m["user_id"] == uid and not m.get("revoked_at"):
                m["revoked_at"] = datetime.now(timezone.utc).isoformat()
        device_token_cache.invalidate_user(uid)

        db_removed = 0
        if persistence_store is not None:
            try:
                db_removed = persistence_store.erase_user(uid)
            except Exception:  # noqa: BLE001
                logger.exception("Failed erasing user %s from Postgres", uid)

    return {"status": "erased", "user_id": uid, "deleted_events": max(mem_removed, db_removed)}
