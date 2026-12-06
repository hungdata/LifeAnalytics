"""
FastAPI Service for LifeAnalytics RescueTime AI System (v4.0 — REA Parity).

Provides:
- `POST /api/v1/live/heartbeat`: Real-time 2s Continuous Interval Merger (zero 300s lag!)
- `GET  /api/v1/live/status`: Live Now banner, Productivity Pulse (0–100), 5-level breakdown,
  Daily Review metrics (`distraction_shifts_per_hour`, `comm_shifts_per_hour`,
  `focus_sessions_completed`, `goal_pace_message`), Top Apps/Sites, and FocusTime state
- `POST /api/v1/focustime/start` (supports `block_level=1` Standard `-2` and `block_level=2`
  Strict `-2` & `-1` Comms) & `POST /api/v1/focustime/stop`
- `POST /api/v1/rules/override`: Instant `-2..+2` custom app/domain productivity rating
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from backend.app.persistence import build_store_from_env, load_local_env_files
from backend.app.privacy import is_excluded_web_source, sanitize_text, sanitize_url
from backend.app.schemas import (
    AIInsightsRequest,
    BatchEventIngestRequest,
    BatchEventIngestResponse,
    EraseUserDataRequest,
    FeedbackRequest,
    FocusTimeBlocklistAddRequest,
    FocusTimeRecordBlockRequest,
    FocusTimeStartRequest,
    FocusTimeStopRequest,
    LiveHeartbeatRequest,
    MacOSPermissionTriggerRequest,
    RefreshLiveSuggestionRequest,
    RuleOverrideRequest,
    UserGoalRequest,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    DEFAULT_BLOCKED_APPS,
    DEFAULT_BLOCKED_DOMAINS,
    LEVEL_LABELS,
    OpenAIStudyCoach,
    classify_rescuetime_activity,
)
from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse
from web_workspace.focus_room import build_deepwork_portal_html

# Load `.env.local` (Neon `neon env pull`) then `.env` when running outside pytest.
if "pytest" not in sys.modules:
    load_local_env_files()

DEFAULT_TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh"))

COMM_MARKERS = (
    "zalo",
    "telegram",
    "messenger",
    "discord",
    "slack",
    "mail",
    "gmail",
    "zoom",
    "messages",
)

logger = logging.getLogger("lifeanalytics.backend")

# Optional Postgres snapshot store (enabled only when DATABASE_URL is set, e.g. Neon on Render).
persistence_store = build_store_from_env()


@asynccontextmanager
async def _lifespan(_app: FastAPI):  # noqa: ANN202
    if persistence_store is not None:
        try:
            persistence_store.load_into(repo)
            persistence_store.start(repo)
        except Exception:  # noqa: BLE001 - keep serving in-memory if DB is unreachable
            logger.exception("PostgreSQL unavailable at startup; running in-memory only")
    yield
    if persistence_store is not None:
        persistence_store.stop(repo)


app = FastAPI(
    title="LifeAnalytics RescueTime AI Backend",
    version="4.0.0",
    description="Real-Time RescueTime Heartbeat Merger, 2-Level FocusTime Shield, Daily Review & OpenAI Coach",
    lifespan=_lifespan,
)


@app.middleware("http")
async def _require_api_key(request: Request, call_next):  # noqa: ANN001, ANN202
    """When `LIFE_API_KEY` is set (cloud deploy), every `/api/*` call must send `X-API-Key`."""
    expected = os.getenv("LIFE_API_KEY", "").strip()
    if expected and request.url.path.startswith("/api/") and request.method != "OPTIONS":
        supplied = request.headers.get("x-api-key") or request.query_params.get("api_key") or ""
        if not hmac.compare_digest(supplied.strip().encode(), expected.encode()):
            return JSONResponse(status_code=401, content={"detail": "Missing or invalid X-API-Key"})
    return await call_next(request)


# Added last => outermost, so even 401 responses carry CORS headers for browser clients.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RescueTimeStateRepository:
    """Real-time state store managing finalized intervals, live open sessions, FocusTime & shifts."""

    def __init__(self) -> None:
        self.events_by_key: dict[str, dict[str, Any]] = {}
        self.open_sessions: dict[str, dict[str, Any]] = {}
        self.last_heartbeat_meta: dict[str, dict[str, Any]] = {}
        self.context_switches: dict[str, int] = {}
        self.distraction_shifts: dict[str, int] = {}
        self.comm_shifts: dict[str, int] = {}
        self.focustime_by_user: dict[str, dict[str, Any]] = {}
        self.custom_blocked_apps: dict[str, list[str]] = {}
        self.custom_blocked_domains: dict[str, list[str]] = {}
        self.rule_overrides: dict[str, dict[str, dict[str, Any]]] = {}
        self.permissions_by_user: dict[str, dict[str, Any]] = {}
        self.pending_permission_prompt: dict[str, bool] = {}
        self.live_ai_suggestions: dict[str, dict[str, Any]] = {}
        self.ai_in_flight: set[str] = set()
        self.ai_lock = threading.Lock()
        self.feedback: list[dict[str, Any]] = []
        self.goals: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.events_by_key.clear()
        self.open_sessions.clear()
        self.last_heartbeat_meta.clear()
        self.context_switches.clear()
        self.distraction_shifts.clear()
        self.comm_shifts.clear()
        self.focustime_by_user.clear()
        self.custom_blocked_apps.clear()
        self.custom_blocked_domains.clear()
        self.rule_overrides.clear()
        self.permissions_by_user.clear()
        self.pending_permission_prompt.clear()
        self.live_ai_suggestions.clear()
        with self.ai_lock:
            self.ai_in_flight.clear()
        self.feedback.clear()
        self.goals.clear()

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
            "start_time": sess["start_dt"].isoformat(),
            "end_time": sess["end_dt"].isoformat(),
            "duration_sec": round(float(sess["duration_sec"]), 2),
            "hidden_duration_sec": 0.0,
            "tab_switches": 0,
            "is_passive_reading": False,
        }
        return self.events_by_key[idem]

    def get_focustime_state(self, user_id: str, now_utc: datetime | None = None) -> dict[str, Any]:
        now = now_utc or datetime.now(timezone.utc)
        ft = self.focustime_by_user.get(user_id)
        extra_apps = self.custom_blocked_apps.get(user_id, [])
        extra_doms = self.custom_blocked_domains.get(user_id, [])
        merged_apps = list(dict.fromkeys(list(DEFAULT_BLOCKED_APPS) + extra_apps))
        base_doms = ft["blocked_domains"] if ft and ft.get("blocked_domains") else list(DEFAULT_BLOCKED_DOMAINS)
        merged_doms = list(dict.fromkeys(list(base_doms) + extra_doms))

        if not ft or not ft.get("is_active"):
            return {
                "is_active": False,
                "remaining_sec": 0,
                "target_minutes": 30,
                "block_level": 1,
                "blocked_attempts": int(ft.get("blocked_attempts", 0)) if ft else 0,
                "blocked_apps": merged_apps,
                "blocked_domains": merged_doms,
            }
        rem = int(round((ft["ends_at"] - now).total_seconds()))
        if rem <= 0:
            ft["is_active"] = False
            return {
                "is_active": False,
                "remaining_sec": 0,
                "target_minutes": ft["target_minutes"],
                "block_level": ft.get("block_level", 1),
                "blocked_attempts": int(ft.get("blocked_attempts", 0)),
                "blocked_apps": merged_apps,
                "blocked_domains": merged_doms,
            }
        return {
            "is_active": True,
            "remaining_sec": rem,
            "target_minutes": ft["target_minutes"],
            "block_level": ft.get("block_level", 1),
            "blocked_attempts": int(ft.get("blocked_attempts", 0)),
            "blocked_apps": merged_apps,
            "blocked_domains": merged_doms,
        }


repo = RescueTimeStateRepository()


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_comm_context(app_name: str, domain: str, title: str) -> bool:
    hay = f"{app_name} {domain} {title}".lower()
    return any(m in hay for m in COMM_MARKERS)


def _schedule_live_ai_suggestion(
    user_id: str,
    current_activity: dict[str, Any],
    today_summary: dict[str, Any],
    focustime: dict[str, Any],
) -> dict[str, Any]:
    """
    Ensure `repo.live_ai_suggestions[user_id]` is always populated immediately (<1ms)
    and spawn a non-blocking background OpenAI refresh when app/site changes or 90s elapse.
    """
    ctx_key = (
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
    elapsed = now_mono - float(existing.get("mono_ts", 0.0))
    context_changed = existing.get("context_key") != ctx_key
    needs_upgrade = existing.get("provider") == "rule_fallback" and coach.is_configured and elapsed >= 4.0
    should_refresh = context_changed or elapsed >= 90.0 or needs_upgrade

    if should_refresh:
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
                    fresh = OpenAIStudyCoach().generate_live_nudge(
                        current_activity=cur_copy,
                        today_summary=tod_copy,
                        focustime=ft_copy,
                    )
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


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def render_deepwork_web_portal() -> HTMLResponse:
    streamlit_url = os.getenv("STREAMLIT_DASHBOARD_URL", "http://127.0.0.1:8501")
    return HTMLResponse(content=build_deepwork_portal_html(streamlit_url=streamlit_url))


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "edition": "rescuetime-ai-v6-proactive",
        "openai_server_key_configured": OpenAIStudyCoach().is_configured,
        "persistence": "postgres" if persistence_store is not None else "memory",
        "persistence_direct_migrations": bool(persistence_store and persistence_store.has_separate_unpooled),
        "api_key_required": bool(os.getenv("LIFE_API_KEY", "").strip()),
    }


@app.post("/api/v1/live/heartbeat")
def ingest_live_heartbeat(hb: LiveHeartbeatRequest) -> dict[str, Any]:
    """Real-time 2s RescueTime heartbeat processor & Continuous Interval Merger."""
    now_utc = _ensure_utc(hb.timestamp)
    ft_state = repo.get_focustime_state(hb.user_id, now_utc)
    trigger_prompt = bool(repo.pending_permission_prompt.pop(hb.user_id, False))

    if hb.ax_trusted is not None or hb.automation_status is not None:
        prev_perm = repo.permissions_by_user.get(hb.user_id, {})
        repo.permissions_by_user[hb.user_id] = {
            "ax_trusted": hb.ax_trusted if hb.ax_trusted is not None else prev_perm.get("ax_trusted"),
            "automation_status": hb.automation_status or prev_perm.get("automation_status", "unknown"),
            "updated_at": now_utc.isoformat(),
        }

    if is_excluded_web_source(hb.window_title, hb.url or hb.domain, hb.app_name):
        return {
            "status": "ignored_privacy_blacklist",
            "is_idle": False,
            "trigger_permission_prompt": trigger_prompt,
            "focustime": {**ft_state, "should_block": False},
        }

    clean_app = sanitize_text(hb.app_name)[:120] or ("Browser" if hb.domain else "Desktop")
    clean_domain = sanitize_text(hb.domain).lower().lstrip("www.")[:180]
    clean_title = sanitize_text(hb.window_title)[:255] or clean_domain or clean_app
    clean_url = sanitize_url(hb.url)

    is_idle = bool(hb.idle_seconds >= 120.0 and not hb.is_audible)
    user_overrides = repo.rule_overrides.get(hb.user_id, {})

    coach = OpenAIStudyCoach()
    clean_app_cat = sanitize_text(hb.app_category).lower()[:120]
    cls_info = coach.classify_activity(
        title=clean_title,
        app_name=clean_app,
        domain=clean_domain,
        app_category=clean_app_cat,
        custom_overrides=user_overrides,
    )
    prod_level = int(cls_info["productivity_level"])
    category = str(cls_info["category"])
    is_comm = _is_comm_context(clean_app, clean_domain, clean_title)

    block_lvl = int(ft_state.get("block_level", 1))
    should_block = False
    dash_host = (urlparse(os.getenv("STREAMLIT_DASHBOARD_URL", "")).hostname or "").lower().lstrip("www.")
    is_own_shield = (
        "focustime_blocked=1" in (hb.url or "")
        or clean_domain in {"127.0.0.1", "localhost"}
        or (bool(dash_host) and clean_domain == dash_host)
        or "lifeanalytics" in clean_app.lower()
        or "lifeanalytics" in clean_title.lower()
    )
    if ft_state["is_active"] and not is_own_shield:
        url_lower = (hb.url or "").lower()
        title_lower = clean_title.lower()
        app_lower = clean_app.lower()
        domain_matched = any(
            clean_domain == bd or clean_domain.endswith(f".{bd}") or bd in clean_domain
            for bd in ft_state["blocked_domains"]
            if clean_domain
        )
        app_matched = any(
            app_lower == ba.lower() or ba.lower() in app_lower
            for ba in ft_state.get("blocked_apps", [])
            if ba
        )
        os_game_cat = "game" in clean_app_cat or "entertainment" in clean_app_cat
        shorts_matched = "youtube.com/shorts" in url_lower or "#shorts" in title_lower
        if prod_level == -2 or domain_matched or app_matched or os_game_cat or shorts_matched:
            should_block = True
        elif block_lvl >= 2 and (prod_level <= -1 or is_comm):
            should_block = True

    if should_block and hb.user_id in repo.focustime_by_user:
        repo.focustime_by_user[hb.user_id]["blocked_attempts"] = (
            int(repo.focustime_by_user[hb.user_id].get("blocked_attempts", 0)) + 1
        )
        ft_state["blocked_attempts"] = repo.focustime_by_user[hb.user_id]["blocked_attempts"]

    repo.last_heartbeat_meta[hb.user_id] = {
        "seen_at": now_utc,
        "is_idle": is_idle,
        "idle_seconds": round(float(hb.idle_seconds), 1),
        "source": hb.source,
        "app_name": clean_app,
        "domain": clean_domain,
        "title": clean_title,
        "category": category,
        "productivity_level": prod_level,
    }

    if is_idle:
        repo.finalize_open_session(hb.user_id)
        return {
            "status": "idle",
            "is_idle": True,
            "productivity_level": prod_level,
            "category": category,
            "trigger_permission_prompt": trigger_prompt,
            "focustime": {**ft_state, "should_block": False},
        }

    sig = (clean_app.lower(), clean_domain, clean_title.lower())
    open_sess = repo.open_sessions.get(hb.user_id)

    if open_sess is not None:
        gap_sec = (now_utc - open_sess["last_seen_dt"]).total_seconds()
        if open_sess["sig"] == sig and 0.0 <= gap_sec < 15.0:
            delta_sec = max(0.5, gap_sec) if gap_sec > 0.0 else 1.0
            open_sess["end_dt"] = now_utc
            open_sess["last_seen_dt"] = now_utc
            open_sess["duration_sec"] += delta_sec
            open_sess["source"] = hb.source
            open_sess["category"] = category
            open_sess["productivity_level"] = prod_level
            return {
                "status": "merged_active",
                "is_idle": False,
                "streak_sec": round(open_sess["duration_sec"], 1),
                "productivity_level": prod_level,
                "level_label": LEVEL_LABELS[prod_level],
                "category": category,
                "trigger_permission_prompt": trigger_prompt,
                "focustime": {**ft_state, "should_block": should_block},
            }

        prev_sig = open_sess["sig"]
        prev_lvl = int(open_sess["productivity_level"])
        repo.finalize_open_session(hb.user_id)
        if prev_sig != sig:
            repo.context_switches[hb.user_id] = repo.context_switches.get(hb.user_id, 0) + 1
            if prev_lvl >= 0 and prod_level < 0:
                repo.distraction_shifts[hb.user_id] = repo.distraction_shifts.get(hb.user_id, 0) + 1
            if is_comm:
                repo.comm_shifts[hb.user_id] = repo.comm_shifts.get(hb.user_id, 0) + 1

    initial_slice = 2.0
    start_dt = now_utc - timedelta(seconds=initial_slice)
    idem = hashlib.sha256(
        f"live|{hb.user_id}|{start_dt.isoformat()}|{clean_app}|{clean_domain}|{clean_title}".encode("utf-8")
    ).hexdigest()[:32]

    repo.open_sessions[hb.user_id] = {
        "idempotency_key": idem,
        "sig": sig,
        "source": hb.source,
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

    # Kick off non-blocking AI suggestion update immediately when foreground app/tab changes
    _schedule_live_ai_suggestion(
        user_id=hb.user_id,
        current_activity={
            "is_tracking": True,
            "is_idle": False,
            "app_name": clean_app,
            "domain": clean_domain,
            "title": clean_title,
            "category": category,
            "productivity_level": prod_level,
            "streak_sec": initial_slice,
        },
        today_summary={
            "productivity_pulse": 75.0 if prod_level > 0 else 40.0,
            "focus_work_sec": sum(
                float(e.get("duration_sec", 0.0))
                for e in repo.events_by_key.values()
                if e.get("user_id") == hb.user_id and int(e.get("productivity_level", 0)) > 0
            ),
            "distracting_sec": sum(
                float(e.get("duration_sec", 0.0))
                for e in repo.events_by_key.values()
                if e.get("user_id") == hb.user_id and int(e.get("productivity_level", 0)) < 0
            ),
            "distraction_shifts_per_hour": float(repo.distraction_shifts.get(hb.user_id, 0)),
        },
        focustime=ft_state,
    )

    return {
        "status": "started_active",
        "is_idle": False,
        "streak_sec": initial_slice,
        "productivity_level": prod_level,
        "level_label": LEVEL_LABELS[prod_level],
        "category": category,
        "trigger_permission_prompt": trigger_prompt,
        "focustime": {**ft_state, "should_block": should_block},
    }


@app.get("/api/v1/live/status")
def get_live_rescuetime_status(
    user_id: str = Query(default="local_user"),
    goal_hours: float = Query(default=4.0, gt=0.0, le=16.0),
) -> dict[str, Any]:
    """Return Live Now activity, Productivity Pulse, Daily Review shift rates, Goal Pace & FocusTime."""
    now_utc = datetime.now(timezone.utc)
    now_local = now_utc.astimezone(DEFAULT_TZ)
    today_local = now_local.date()

    open_sess = repo.open_sessions.get(user_id)
    if open_sess and (now_utc - open_sess["last_seen_dt"]).total_seconds() >= 30.0:
        repo.finalize_open_session(user_id)
        open_sess = None

    today_events: list[dict[str, Any]] = []
    for ev in repo.events_by_key.values():
        if ev["user_id"] != user_id:
            continue
        try:
            ev_dt = datetime.fromisoformat(ev["start_time"].replace("Z", "+00:00")).astimezone(DEFAULT_TZ)
            if ev_dt.date() == today_local:
                today_events.append(dict(ev))
        except ValueError:
            continue

    if open_sess is not None:
        today_events.append(
            {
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
        )

    pulse_info = calculate_productivity_pulse(today_events)
    switches = repo.context_switches.get(user_id, 0) + sum(int(e.get("tab_switches", 0)) for e in today_events)

    active_hours_denom = max(pulse_info["total_active_sec"] / 3600.0, 0.25)
    d_shifts_hr = round(repo.distraction_shifts.get(user_id, 0) / active_hours_denom, 2)
    c_shifts_hr = round(repo.comm_shifts.get(user_id, 0) / active_hours_denom, 2)

    prod_events = [e for e in today_events if int(e.get("productivity_level", 0)) > 0]
    focus_sessions_completed = sum(1 for e in prod_events if float(e.get("duration_sec", 0.0)) >= 300.0)

    focus_work_hours = pulse_info["focus_work_sec"] / 3600.0
    distracting_hours = pulse_info["distracting_sec"] / 3600.0
    avg_sess_min = (pulse_info["focus_work_sec"] / 60.0 / len(prod_events)) if prod_events else 0.0

    # RescueTime Goal Pace calculation
    if focus_work_hours >= goal_hours:
        goal_pace_message = "Goal met!"
    else:
        day_fraction = max(0.05, min(1.0, (now_local.hour - 7) / 14.0))
        if focus_work_hours >= goal_hours * day_fraction * 0.85:
            goal_pace_message = "On pace"
        else:
            goal_pace_message = "Tight pace"

    fscore = calculate_focus_score(
        study_hours=focus_work_hours,
        study_goal_hours=goal_hours,
        avg_session_min=max(avg_sess_min, min(focus_work_hours * 60.0, 45.0)),
        social_media_hours=distracting_hours,
        tab_switches=switches,
        completed_goals=1 if focus_work_hours >= goal_hours else 0,
        total_goals=1,
    )

    grouped: dict[tuple[str, str, str, int], float] = {}
    hourly_map: dict[int, dict[str, float]] = {
        h: {"focus_min": 0.0, "neutral_min": 0.0, "distracting_min": 0.0} for h in range(24)
    }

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

        try:
            hr = datetime.fromisoformat(ev["start_time"].replace("Z", "+00:00")).astimezone(DEFAULT_TZ).hour
            if lvl > 0:
                hourly_map[hr]["focus_min"] += dur / 60.0
            elif lvl < 0:
                hourly_map[hr]["distracting_min"] += dur / 60.0
            else:
                hourly_map[hr]["neutral_min"] += dur / 60.0
        except ValueError:
            pass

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

    hourly_buckets = [
        {
            "hour": h,
            "focus_min": round(vals["focus_min"], 2),
            "neutral_min": round(vals["neutral_min"], 2),
            "distracting_min": round(vals["distracting_min"], 2),
        }
        for h, vals in sorted(hourly_map.items())
    ]

    hb_meta = repo.last_heartbeat_meta.get(user_id)
    if open_sess is not None:
        seen_ago = round(max(0.0, (now_utc - open_sess["last_seen_dt"]).total_seconds()), 1)
        lvl = int(open_sess["productivity_level"])
        current_activity = {
            "is_tracking": True,
            "is_idle": False,
            "idle_seconds": hb_meta["idle_seconds"] if hb_meta else 0.0,
            "source": open_sess["source"],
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
        current_activity = {
            "is_tracking": True,
            "is_idle": bool(hb_meta["is_idle"]),
            "idle_seconds": hb_meta["idle_seconds"],
            "source": hb_meta["source"],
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
        "context_switches": switches,
    }
    ft_now = repo.get_focustime_state(user_id, now_utc)
    live_nudge = _schedule_live_ai_suggestion(
        user_id=user_id,
        current_activity=current_activity,
        today_summary=today_payload,
        focustime=ft_now,
    )

    return {
        "current_activity": current_activity,
        "today": today_payload,
        "focustime": ft_now,
        "live_ai_suggestion": live_nudge,
        "permissions": {
            "ax_trusted": repo.permissions_by_user.get(user_id, {}).get("ax_trusted"),
            "automation_status": repo.permissions_by_user.get(user_id, {}).get("automation_status", "unknown"),
            "pending_prompt": bool(repo.pending_permission_prompt.get(user_id, False)),
        },
        "rule_overrides": repo.rule_overrides.get(user_id, {}),
    }


@app.post("/api/v1/ai/refresh-live-suggestion")
def refresh_live_ai_suggestion(
    req: RefreshLiveSuggestionRequest,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Force an immediate synchronous refresh of `live_ai_suggestion` via OpenAI or rule coach."""
    snapshot = get_live_rescuetime_status(user_id=req.user_id, goal_hours=req.goal_hours)
    custom_key = x_openai_api_key.strip() if x_openai_api_key else None
    coach = OpenAIStudyCoach(api_key=custom_key)
    fresh = coach.generate_live_nudge(
        current_activity=snapshot["current_activity"],
        today_summary=snapshot["today"],
        focustime=snapshot["focustime"],
        force_refresh=True,
    )
    cur = snapshot["current_activity"]
    ctx_key = f"{cur.get('app_name', '')}|{cur.get('domain', '')}|{cur.get('productivity_level', 0)}"
    repo.live_ai_suggestions[req.user_id] = {
        **fresh,
        "context_key": ctx_key,
        "mono_ts": time.monotonic(),
    }
    return {"status": "refreshed", "live_ai_suggestion": fresh}


@app.post("/api/v1/macos/request-permissions")
def request_macos_permissions(req: MacOSPermissionTriggerRequest) -> dict[str, Any]:
    """
    Queue a one-shot permission request consumed by `LifeAnalytics.app` on its next 2s
    heartbeat, and optionally open macOS System Settings -> Privacy & Security directly.
    """
    repo.pending_permission_prompt[req.user_id] = True
    opened_settings = False

    hb_meta = repo.last_heartbeat_meta.get(req.user_id)
    native_app_recent = bool(
        hb_meta
        and hb_meta.get("source") == "macos_native_app"
        and (datetime.now(timezone.utc) - hb_meta["seen_at"]).total_seconds() < 10.0
    )

    # If LifeAnalytics.app is not actively polling yet and we are on macOS, open System Settings directly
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
        "user_id": req.user_id,
        "native_app_polling": native_app_recent,
        "opened_settings_fallback": opened_settings,
    }


@app.post("/api/v1/focustime/start")
def start_focustime(req: FocusTimeStartRequest) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    domains = [
        d.strip().lower().lstrip("www.")
        for d in (req.blocked_domains or DEFAULT_BLOCKED_DOMAINS)
        if d.strip()
    ]
    prev_attempts = int(repo.focustime_by_user.get(req.user_id, {}).get("blocked_attempts", 0))
    repo.focustime_by_user[req.user_id] = {
        "is_active": True,
        "target_minutes": req.target_minutes,
        "block_level": req.block_level,
        "blocked_attempts": prev_attempts,
        "started_at": now_utc,
        "ends_at": now_utc + timedelta(minutes=req.target_minutes),
        "blocked_domains": domains,
    }
    return repo.get_focustime_state(req.user_id, now_utc)


@app.post("/api/v1/focustime/record-block")
def record_focustime_block(req: FocusTimeRecordBlockRequest) -> dict[str, Any]:
    """Increment blocked distraction attempts counter when native Shield intercepts a site/app."""
    ft = repo.focustime_by_user.get(req.user_id)
    if ft is not None:
        ft["blocked_attempts"] = int(ft.get("blocked_attempts", 0)) + 1
    return {
        "status": "recorded",
        "blocked_target": sanitize_text(req.blocked_target),
        "focustime": repo.get_focustime_state(req.user_id),
    }


@app.post("/api/v1/focustime/blocklist")
def add_custom_focustime_blocklist(req: FocusTimeBlocklistAddRequest) -> dict[str, Any]:
    """Add any custom macOS app name (e.g. `Chess`, `Music`) or website domain to Hyper-Focus blocklist."""
    raw = sanitize_text(req.target_app_or_domain).strip()
    if not raw:
        raise HTTPException(status_code=400, detail="target_app_or_domain must not be empty")

    if "." in raw and " " not in raw:
        clean_dom = raw.lower().lstrip("www.")
        doms = repo.custom_blocked_domains.setdefault(req.user_id, [])
        if clean_dom not in doms:
            doms.append(clean_dom)
    else:
        apps = repo.custom_blocked_apps.setdefault(req.user_id, [])
        if raw not in apps:
            apps.append(raw)

    # Also rate it -2 Very Distracting in user rules so Pulse & Shield treat it consistently
    user_rules = repo.rule_overrides.setdefault(req.user_id, {})
    user_rules[raw.lower()] = {"productivity_level": -2, "category": "Entertainment"}

    return {
        "status": "added",
        "target": raw,
        "focustime": repo.get_focustime_state(req.user_id),
    }


@app.post("/api/v1/focustime/stop")
def stop_focustime(req: FocusTimeStopRequest) -> dict[str, Any]:
    if req.user_id in repo.focustime_by_user:
        repo.focustime_by_user[req.user_id]["is_active"] = False
    return repo.get_focustime_state(req.user_id)


@app.post("/api/v1/rules/override")
def set_rule_override(req: RuleOverrideRequest) -> dict[str, Any]:
    pat = sanitize_text(req.pattern).lower().strip()
    if not pat:
        raise HTTPException(status_code=400, detail="pattern must not be empty")

    user_rules = repo.rule_overrides.setdefault(req.user_id, {})
    user_rules[pat] = {
        "productivity_level": req.productivity_level,
        "category": req.category,
    }

    for ev in repo.events_by_key.values():
        if ev["user_id"] == req.user_id:
            hay = f"{ev.get('app_name', '')} {ev.get('domain', '')} {ev.get('title', '')}".lower()
            if pat in hay:
                ev["productivity_level"] = req.productivity_level
                ev["category"] = req.category

    open_sess = repo.open_sessions.get(req.user_id)
    if open_sess:
        hay = f"{open_sess['app_name']} {open_sess['domain']} {open_sess['title']}".lower()
        if pat in hay:
            open_sess["productivity_level"] = req.productivity_level
            open_sess["category"] = req.category

    return {
        "status": "updated",
        "pattern": pat,
        "productivity_level": req.productivity_level,
        "level_label": LEVEL_LABELS[req.productivity_level],
        "category": req.category,
    }


@app.post("/api/v1/events/ingest", response_model=BatchEventIngestResponse)
def ingest_web_events(batch: BatchEventIngestRequest) -> BatchEventIngestResponse:
    accepted = 0
    duplicates = 0
    excluded = 0

    for item in batch.events:
        if is_excluded_web_source(item.title, item.url, item.app_name):
            excluded += 1
            continue
        if item.idempotency_key in repo.events_by_key:
            duplicates += 1
            continue

        clean_title = sanitize_text(item.title)
        if item.productivity_level is not None:
            lvl = item.productivity_level
        else:
            lvl = int(
                classify_rescuetime_activity(
                    app_name=item.app_name,
                    domain=item.domain,
                    title=clean_title,
                    custom_overrides=repo.rule_overrides.get(item.user_id, {}),
                )["productivity_level"]
            )

        repo.events_by_key[item.idempotency_key] = {
            "idempotency_key": item.idempotency_key,
            "user_id": item.user_id,
            "source": item.source,
            "app_name": sanitize_text(item.app_name),
            "domain": sanitize_text(item.domain).lower(),
            "title": clean_title,
            "category": item.category,
            "productivity_level": lvl,
            "url": sanitize_url(item.url),
            "start_time": item.start_time.isoformat(),
            "end_time": item.end_time.isoformat(),
            "duration_sec": item.duration_sec,
            "hidden_duration_sec": item.hidden_duration_sec,
            "tab_switches": item.tab_switches,
            "is_passive_reading": item.is_passive_reading,
        }
        accepted += 1

    return BatchEventIngestResponse(
        accepted=accepted,
        duplicates_skipped=duplicates,
        excluded_privacy_skipped=excluded,
    )


@app.post("/api/v1/feedback")
def submit_classification_feedback(payload: FeedbackRequest) -> dict[str, Any]:
    entry = {
        "user_id": payload.user_id,
        "pattern_text": sanitize_text(payload.pattern_text),
        "predicted_category": payload.predicted_category,
        "corrected_category": payload.corrected_category,
        "productivity_level": payload.productivity_level,
    }
    repo.feedback.append(entry)
    return {"status": "recorded", "feedback_count": len(repo.feedback)}


@app.post("/api/v1/goals")
def upsert_user_goal(payload: UserGoalRequest) -> dict[str, Any]:
    goal = {
        "user_id": payload.user_id,
        "title": sanitize_text(payload.title),
        "target_study_hours": payload.target_study_hours,
        "is_completed": payload.is_completed,
    }
    repo.goals.append(goal)
    return {"status": "saved", "goal": goal}


@app.get("/api/v1/goals")
def list_user_goals(user_id: str = Query(default="local_user")) -> dict[str, Any]:
    return {"user_id": user_id, "goals": [g for g in repo.goals if g["user_id"] == user_id]}


@app.get("/api/v1/analytics/daily")
def get_daily_analytics(
    user_id: str = Query(default="local_user"),
    target_date: str | None = Query(default=None, alias="date"),
) -> dict[str, Any]:
    day_str = target_date or date.today().isoformat()
    user_events = [
        ev
        for ev in repo.events_by_key.values()
        if ev["user_id"] == user_id and ev["start_time"].startswith(day_str)
    ]
    pulse = calculate_productivity_pulse(user_events)
    tab_switches = sum(int(e.get("tab_switches", 0)) for e in user_events)
    study_hours = pulse["focus_work_sec"] / 3600.0
    avg_sess_min = (pulse["focus_work_sec"] / 60.0 / len(user_events)) if user_events else 0.0

    score = calculate_focus_score(
        study_hours=study_hours,
        study_goal_hours=4.0,
        avg_session_min=avg_sess_min,
        social_media_hours=pulse["distracting_sec"] / 3600.0,
        tab_switches=tab_switches,
    )
    return {
        "user_id": user_id,
        "date": day_str,
        "event_count": len(user_events),
        "total_active_sec": pulse["total_active_sec"],
        "productivity_pulse": pulse["pulse_score"],
        "study_hours": round(study_hours, 2),
        "tab_switches": tab_switches,
        "focus_score": score.total_score,
        "focus_band": score.band_label,
    }


@app.post("/api/v1/ai/insights")
def create_ai_study_insights(
    req: AIInsightsRequest,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    score = calculate_focus_score(
        study_hours=req.study_hours,
        study_goal_hours=req.study_goal_hours,
        avg_session_min=req.avg_session_min,
        social_media_hours=req.social_media_hours,
        tab_switches=req.tab_switches,
    )
    effective_key = (x_openai_api_key or os.getenv("OPENAI_API_KEY", "")).strip()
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
    return {"focus_score": score.to_dict(), "insight": insight}


@app.get("/api/v1/privacy/export")
def export_user_data(user_id: str = Query(...)) -> dict[str, Any]:
    events = [e for e in repo.events_by_key.values() if e["user_id"] == user_id]
    goals = [g for g in repo.goals if g["user_id"] == user_id]
    feedback = [f for f in repo.feedback if f["user_id"] == user_id]
    return {"user_id": user_id, "events": events, "goals": goals, "feedback": feedback}


@app.post("/api/v1/privacy/erase-user-data")
def erase_user_data(req: EraseUserDataRequest) -> dict[str, Any]:
    if not req.confirm_erasure:
        raise HTTPException(status_code=400, detail="confirm_erasure must be True")
    repo.open_sessions.pop(req.user_id, None)
    repo.last_heartbeat_meta.pop(req.user_id, None)
    repo.focustime_by_user.pop(req.user_id, None)
    keys_to_remove = [k for k, v in repo.events_by_key.items() if v["user_id"] == req.user_id]
    for k in keys_to_remove:
        del repo.events_by_key[k]
    repo.goals = [g for g in repo.goals if g["user_id"] != req.user_id]
    repo.feedback = [f for f in repo.feedback if f["user_id"] != req.user_id]
    if persistence_store is not None:
        try:
            persistence_store.flush(repo)
        except Exception:  # noqa: BLE001 - erasure already succeeded in memory
            logger.exception("Immediate persistence flush after erase_user_data failed")
    return {"status": "erased", "user_id": req.user_id, "deleted_events": len(keys_to_remove)}
