"""
LifeAnalytics — Personal Data Intelligence Dashboard (Streamlit MVP).

Domain 5 (Hiếu — Frontend Dashboard, DevOps & QA)
Strict Real-Data Policy:
- Connects ONLY to real local ActivityWatch (`ACTIVITYWATCH_URL`) and/or FastAPI
  Backend (`BACKEND_URL`) & PostgreSQL (`DATABASE_URL`).
- NEVER fabricates mock users, fake social profiles, or synthetic activity logs.
- Provides a clearly labeled Mathematical Focus Score Formula Simulator so users
  can explore the 35% / 30% / 20% / 15% equation interactively.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

# -----------------------------------------------------------------------------
# Configuration & Constants
# -----------------------------------------------------------------------------
DEFAULT_AW_URL = os.getenv("ACTIVITYWATCH_URL", "http://localhost:5600/api/0").rstrip("/")
DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
DEFAULT_DATABASE_URL = os.getenv("DATABASE_URL", "")
DEFAULT_TIMEZONE = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")

DEFAULT_EXCLUDED_APPS = [
    app.strip()
    for app in os.getenv(
        "PRIVACY_EXCLUDED_APPS",
        "1Password,Bitwarden,Keychain Access,KeePassXC,Authy,Banking",
    ).split(",")
    if app.strip()
]

SENSITIVE_QUERY_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "session",
    "sessionid",
    "sig",
    "signature",
    "code",
    "auth",
}

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
URL_REGEX = re.compile(r"https?://[^\s]+")

PASSIVE_LEARNING_KEYWORDS = (
    "coursera",
    "edx",
    "udemy",
    "mit opencourseware",
    "stanford",
    "lecture",
    "bài giảng",
    "giáo trình",
    "arxiv",
    "pdf",
    "documentation",
    "docs",
)

CATEGORY_COLORS: dict[str, str] = {
    "Coding": "#2563EB",
    "Education": "#10B981",
    "Productivity": "#06B6D4",
    "Social Media": "#EF4444",
    "Entertainment": "#F59E0B",
    "Personal": "#8B5CF6",
    "Other": "#64748B",
}


# -----------------------------------------------------------------------------
# Data Structures
# -----------------------------------------------------------------------------
@dataclass
class ConnectionHealth:
    """Represents real-time health status of an external data source."""

    name: str
    endpoint: str
    is_online: bool
    latency_ms: float | None
    detail: str
    buckets: list[str]


@dataclass
class FocusScoreBreakdown:
    """Detailed mathematical output of the 4-pillar Focus Score formula."""

    total_score: float
    band_label: str
    band_color: str
    study_subscore: float
    continuity_subscore: float
    discipline_subscore: float
    goal_subscore: float
    normalized_weights: tuple[float, float, float, float]


# -----------------------------------------------------------------------------
# Privacy Scrubbing & Rule-Based Classification Helpers
# -----------------------------------------------------------------------------
def _scrub_single_url(match: re.Match[str]) -> str:
    """Redact sensitive query parameters inside a matched URL token."""
    raw_url = match.group(0)
    try:
        parsed = urlparse(raw_url)
        if parsed.query:
            safe_params = [
                (k, "[REDACTED]" if k.lower() in SENSITIVE_QUERY_KEYS else v)
                for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            ]
            return urlunparse(parsed._replace(query=urlencode(safe_params)))
    except ValueError:
        pass
    return raw_url


def scrub_sensitive_text(text: str) -> str:
    """Strip emails and OAuth/session query secrets before displaying or syncing."""
    if not text:
        return ""
    cleaned = URL_REGEX.sub(_scrub_single_url, text)
    cleaned = EMAIL_REGEX.sub("[REDACTED_EMAIL]", cleaned)
    return cleaned


def is_app_excluded(app_name: str, excluded_apps: list[str]) -> bool:
    """Return True if the application matches the user's local privacy exclusion list."""
    app_lower = (app_name or "").lower()
    return any(excl.lower() in app_lower for excl in excluded_apps if excl.strip())


def classify_real_event(app_name: str, title: str, url: str = "") -> str:
    """
    Deterministic Tier-1 classifier for live ActivityWatch telemetry.
    Attempts to delegate to `ml_engine` when installed, with a clean built-in ruleset.
    """
    combined = f"{app_name} {title} {url}".lower()

    coding_markers = (
        "code",
        "vscode",
        "visual studio",
        "pycharm",
        "intellij",
        "cursor",
        "terminal",
        "iterm",
        "warp",
        "github",
        "gitlab",
        "stackoverflow",
        "docker",
        "dbeaver",
        "pgadmin",
        "postman",
        ".py",
        ".ts",
        ".dart",
        ".kt",
        ".sql",
    )
    if any(marker in combined for marker in coding_markers):
        return "Coding"

    education_markers = (
        "coursera",
        "udemy",
        "edx",
        "kaggle",
        "arxiv",
        "leetcode",
        "hackerrank",
        "scholar",
        "documentation",
        "docs.",
        "kafka",
        "spark",
        "airflow",
        "bài giảng",
        "học",
        "ôn thi",
        "giải thích thuật toán",
        "machine learning",
        "deep learning",
        "data engineering",
    )
    if any(marker in combined for marker in education_markers):
        return "Education"

    social_markers = (
        "facebook",
        "instagram",
        "tiktok",
        "threads.net",
        "twitter",
        "x.com",
        "reddit",
        "zalo",
        "messenger",
        "discord",
        "telegram",
    )
    if any(marker in combined for marker in social_markers):
        return "Social Media"

    entertainment_markers = (
        "netflix",
        "spotify",
        "steam",
        "valorant",
        "league of legends",
        "twitch",
        "bilibili",
        "phim",
        "music",
        "gaming",
    )
    if any(marker in combined for marker in entertainment_markers):
        return "Entertainment"
    if "youtube" in combined:
        if any(kw in combined for kw in PASSIVE_LEARNING_KEYWORDS):
            return "Education"
        return "Entertainment"

    productivity_markers = (
        "notion",
        "obsidian",
        "calendar",
        "google docs",
        "sheets",
        "slides",
        "word",
        "excel",
        "powerpoint",
        "slack",
        "jira",
        "linear",
        "anki",
    )
    if any(marker in combined for marker in productivity_markers):
        return "Productivity"

    personal_markers = ("du lịch", "shopping", "shopee", "lazada", "tiki", "mail", "gmail")
    if any(marker in combined for marker in personal_markers):
        return "Personal"

    return "Other"


# -----------------------------------------------------------------------------
# Focus Score Mathematical Engine (35% / 30% / 20% / 15%)
# -----------------------------------------------------------------------------
def compute_focus_score(
    study_hours: float,
    study_goal_hours: float,
    avg_session_min: float,
    social_media_hours: float,
    interruption_count: int,
    completed_goals: int,
    total_goals: int,
    weights: tuple[float, float, float, float] = (0.35, 0.30, 0.20, 0.15),
    target_session_min: float = 50.0,
) -> FocusScoreBreakdown:
    """
    Calculate bounded Focus Score in [0, 100] from the 4 behavioral pillars:
      1. Study/Work Goal Achievement Ratio (default 35%)
      2. Deep Focus Session Continuity (default 30%)
      3. Context-Switching & Distraction Discipline (default 20%)
      4. Daily Goal Completion Rate (default 15%)
    """
    w_sum = sum(weights)
    if w_sum <= 0:
        norm_w = (0.35, 0.30, 0.20, 0.15)
    else:
        norm_w = (
            weights[0] / w_sum,
            weights[1] / w_sum,
            weights[2] / w_sum,
            weights[3] / w_sum,
        )

    safe_goal_hours = max(study_goal_hours, 0.25)
    study_ratio = min(max(study_hours, 0.0) / safe_goal_hours, 1.15)
    study_subscore = min(100.0, (study_ratio / 1.0) * 100.0)

    safe_target_session = max(target_session_min, 15.0)
    continuity_subscore = min(100.0, max(0.0, (avg_session_min / safe_target_session) * 100.0))

    # Exponential decay penalty on context-switching interruptions + excess social media
    interruption_penalty = 0.045 * max(0, interruption_count)
    social_ratio = max(0.0, social_media_hours) / max(study_hours + social_media_hours, 1.0)
    social_penalty = 1.25 * social_ratio
    discipline_subscore = 100.0 * float(np.exp(-(interruption_penalty + social_penalty)))

    if total_goals <= 0:
        goal_subscore = study_subscore
    else:
        goal_subscore = min(100.0, max(0.0, (completed_goals / total_goals) * 100.0))

    raw_total = (
        norm_w[0] * study_subscore
        + norm_w[1] * continuity_subscore
        + norm_w[2] * discipline_subscore
        + norm_w[3] * goal_subscore
    )
    total_score = round(float(np.clip(raw_total, 0.0, 100.0)), 1)

    if total_score >= 85.0:
        band_label, band_color = "Xuất sắc (Deep Flow)", "#10B981"
    elif total_score >= 70.0:
        band_label, band_color = "Khá tốt (Productive)", "#2563EB"
    elif total_score >= 50.0:
        band_label, band_color = "Trung bình (Fragmented)", "#F59E0B"
    else:
        band_label, band_color = "Cần cải thiện (High Distraction)", "#EF4444"

    return FocusScoreBreakdown(
        total_score=total_score,
        band_label=band_label,
        band_color=band_color,
        study_subscore=round(study_subscore, 1),
        continuity_subscore=round(continuity_subscore, 1),
        discipline_subscore=round(discipline_subscore, 1),
        goal_subscore=round(goal_subscore, 1),
        normalized_weights=norm_w,
    )


# -----------------------------------------------------------------------------
# Live External Connectors (ActivityWatch & FastAPI Backend)
# -----------------------------------------------------------------------------
def check_activitywatch_health(aw_url: str, timeout_sec: float = 2.5) -> ConnectionHealth:
    """Probe local ActivityWatch REST API and list real discovered buckets."""
    start_clock = datetime.now(timezone.utc)
    try:
        info_resp = requests.get(f"{aw_url}/info", timeout=timeout_sec)
        info_resp.raise_for_status()
        buckets_resp = requests.get(f"{aw_url}/buckets/", timeout=timeout_sec)
        buckets_resp.raise_for_status()
        latency = (datetime.now(timezone.utc) - start_clock).total_seconds() * 1000.0
        buckets_payload = buckets_resp.json()
        bucket_ids = sorted(buckets_payload.keys()) if isinstance(buckets_payload, dict) else []
        aw_version = info_resp.json().get("version", "unknown")
        return ConnectionHealth(
            name="ActivityWatch Local Server",
            endpoint=aw_url,
            is_online=True,
            latency_ms=round(latency, 1),
            detail=f"Connected (version {aw_version}, {len(bucket_ids)} buckets)",
            buckets=bucket_ids,
        )
    except requests.RequestException as exc:
        return ConnectionHealth(
            name="ActivityWatch Local Server",
            endpoint=aw_url,
            is_online=False,
            latency_ms=None,
            detail=f"Offline or unreachable ({exc.__class__.__name__})",
            buckets=[],
        )


def check_backend_health(backend_url: str, timeout_sec: float = 2.5) -> ConnectionHealth:
    """Probe FastAPI Backend `/health` endpoint."""
    start_clock = datetime.now(timezone.utc)
    try:
        resp = requests.get(f"{backend_url}/health", timeout=timeout_sec)
        resp.raise_for_status()
        latency = (datetime.now(timezone.utc) - start_clock).total_seconds() * 1000.0
        payload = resp.json() if resp.content else {}
        status_label = payload.get("status", "ok")
        return ConnectionHealth(
            name="FastAPI Ingestion & Analytics API",
            endpoint=backend_url,
            is_online=True,
            latency_ms=round(latency, 1),
            detail=f"Healthy (status={status_label})",
            buckets=[],
        )
    except requests.RequestException as exc:
        return ConnectionHealth(
            name="FastAPI Ingestion & Analytics API",
            endpoint=backend_url,
            is_online=False,
            latency_ms=None,
            detail=f"Offline ({exc.__class__.__name__})",
            buckets=[],
        )


def subtract_afk_from_interval(
    ev_start: datetime,
    ev_end: datetime,
    afk_intervals: list[tuple[datetime, datetime]],
) -> float:
    """Return active duration in seconds after subtracting overlapping True-AFK intervals."""
    if ev_end <= ev_start:
        return 0.0
    segments: list[tuple[datetime, datetime]] = [(ev_start, ev_end)]
    for afk_s, afk_e in afk_intervals:
        if afk_e <= ev_start or afk_s >= ev_end:
            continue
        next_segments: list[tuple[datetime, datetime]] = []
        for seg_s, seg_e in segments:
            if afk_e <= seg_s or afk_s >= seg_e:
                next_segments.append((seg_s, seg_e))
            else:
                if afk_s > seg_s:
                    next_segments.append((seg_s, afk_s))
                if afk_e < seg_e:
                    next_segments.append((afk_e, seg_e))
        segments = next_segments
        if not segments:
            return 0.0
    return sum((seg_e - seg_s).total_seconds() for seg_s, seg_e in segments)


def fetch_live_activitywatch_dataframe(
    aw_url: str,
    buckets: list[str],
    days_back: int,
    excluded_apps: list[str],
    tz_name: str = DEFAULT_TIMEZONE,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Pull real window/web/vscode and AFK events from local ActivityWatch,
    scrub PII/excluded apps locally, apply Smart AFK subtraction, and return a DataFrame.
    """
    local_tz = ZoneInfo(tz_name)
    now_local = datetime.now(local_tz)
    start_local = (now_local - timedelta(days=max(days_back - 1, 0))).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    start_iso = start_local.astimezone(timezone.utc).isoformat()
    end_iso = now_local.astimezone(timezone.utc).isoformat()

    window_buckets = [b for b in buckets if b.startswith("aw-watcher-window")]
    afk_buckets = [b for b in buckets if b.startswith("aw-watcher-afk")]
    web_buckets = [b for b in buckets if b.startswith("aw-watcher-web")]
    vscode_buckets = [b for b in buckets if b.startswith("aw-watcher-vscode")]

    afk_intervals: list[tuple[datetime, datetime]] = []
    for afk_b in afk_buckets:
        try:
            resp = requests.get(
                f"{aw_url}/buckets/{afk_b}/events",
                params={"start": start_iso, "end": end_iso, "limit": -1},
                timeout=5.0,
            )
            if resp.ok:
                for item in resp.json():
                    if item.get("data", {}).get("status") == "afk":
                        ts = datetime.fromisoformat(item["timestamp"].replace("Z", "+00:00"))
                        dur = float(item.get("duration", 0.0))
                        if dur > 0:
                            afk_intervals.append((ts, ts + timedelta(seconds=dur)))
        except (requests.RequestException, ValueError, KeyError):
            continue

    afk_intervals.sort(key=lambda pair: pair[0])

    records: list[dict[str, Any]] = []
    excluded_count = 0
    afk_trimmed_sec = 0.0

    target_buckets = window_buckets + web_buckets + vscode_buckets
    for bucket_id in target_buckets:
        source_type = (
            "window"
            if bucket_id.startswith("aw-watcher-window")
            else ("web" if bucket_id.startswith("aw-watcher-web") else "vscode")
        )
        try:
            resp = requests.get(
                f"{aw_url}/buckets/{bucket_id}/events",
                params={"start": start_iso, "end": end_iso, "limit": -1},
                timeout=6.0,
            )
            if not resp.ok:
                continue
            raw_events = resp.json()
        except (requests.RequestException, ValueError):
            continue

        for ev in raw_events:
            try:
                raw_dur = float(ev.get("duration", 0.0))
                if raw_dur <= 0:
                    continue
                ev_start_utc = datetime.fromisoformat(ev["timestamp"].replace("Z", "+00:00"))
                ev_end_utc = ev_start_utc + timedelta(seconds=raw_dur)
                data_field = ev.get("data", {}) or {}

                app_name = str(
                    data_field.get("app")
                    or data_field.get("language")
                    or ("Browser" if source_type == "web" else "VS Code")
                )
                if is_app_excluded(app_name, excluded_apps):
                    excluded_count += 1
                    continue

                raw_title = str(
                    data_field.get("title")
                    or data_field.get("project")
                    or data_field.get("file")
                    or ""
                )
                raw_url = str(data_field.get("url") or "")
                safe_title = scrub_sensitive_text(raw_title)
                safe_url = scrub_sensitive_text(raw_url)

                # Smart AFK Subtraction: preserve Passive Learning up to 25 minutes
                combined_lower = f"{app_name} {safe_title} {safe_url}".lower()
                is_passive_learning = (
                    any(kw in combined_lower for kw in PASSIVE_LEARNING_KEYWORDS)
                    and raw_dur <= 1500.0
                )

                if source_type == "window" and afk_intervals and not is_passive_learning:
                    active_dur = subtract_afk_from_interval(ev_start_utc, ev_end_utc, afk_intervals)
                    afk_trimmed_sec += max(0.0, raw_dur - active_dur)
                else:
                    active_dur = raw_dur

                if active_dur < 1.0:
                    continue

                ev_local = ev_start_utc.astimezone(local_tz)
                category = classify_real_event(app_name, safe_title, safe_url)

                records.append(
                    {
                        "bucket": bucket_id,
                        "source": source_type,
                        "start_local": ev_local,
                        "date": ev_local.date(),
                        "hour": ev_local.hour,
                        "weekday_idx": ev_local.weekday(),
                        "weekday_name": ev_local.strftime("%a"),
                        "app": app_name,
                        "title": safe_title[:120],
                        "category": category,
                        "raw_duration_sec": raw_dur,
                        "active_duration_sec": active_dur,
                        "active_minutes": active_dur / 60.0,
                    }
                )
            except (KeyError, ValueError, TypeError):
                continue

    stats = {
        "excluded_events": excluded_count,
        "afk_trimmed_minutes": round(afk_trimmed_sec / 60.0, 1),
        "window_buckets": window_buckets,
        "afk_buckets": afk_buckets,
        "web_buckets": web_buckets,
        "vscode_buckets": vscode_buckets,
    }
    if not records:
        return pd.DataFrame(), stats

    df = pd.DataFrame(records).sort_values("start_local", ascending=True).reset_index(drop=True)
    return df, stats


def fetch_backend_daily_metrics(backend_url: str, target_date: str) -> dict[str, Any] | None:
    """Query FastAPI `/api/v1/analytics/daily` when backend is online."""
    try:
        resp = requests.get(
            f"{backend_url}/api/v1/analytics/daily",
            params={"date": target_date},
            timeout=3.0,
        )
        if resp.ok:
            data = resp.json()
            if isinstance(data, dict) and data:
                return data
    except requests.RequestException:
        pass
    return None


# -----------------------------------------------------------------------------
# UI Rendering Sections
# -----------------------------------------------------------------------------
def render_onboarding_empty_state(aw_health: ConnectionHealth, api_health: ConnectionHealth) -> None:
    """Display honest setup instructions when no live ActivityWatch or Backend data exists."""
    st.info(
        "**Chế độ Dữ liệu Thực Nghiêm ngặt (Strict Real-Data Policy):** "
        "LifeAnalytics tuyệt đối không hiển thị dữ liệu giả lập hay hồ sơ ảo. "
        "Hiện chưa phát hiện sự kiện thực từ ActivityWatch hoặc FastAPI Backend trên máy của bạn."
    )
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("### 1. Bật thu thập tự động trên MacBook / PC")
        st.markdown(
            "1. Tải và mở **ActivityWatch** (`https://activitywatch.net/`).\n"
            "2. Trên macOS: vào **System Settings → Privacy & Security → Accessibility** "
            "và cấp quyền cho `ActivityWatch` (`aw-watcher-window`).\n"
            "3. Xác nhận REST API đang chạy tại `http://localhost:5600/api/0/info`.\n"
            "4. Nhấn **Làm mới kết nối** ở thanh bên trái để nạp dữ liệu cửa sổ và AFK thực tế."
        )
        st.code("curl http://localhost:5600/api/0/info", language="bash")
    with col_b:
        st.markdown("### 2. Khởi chạy Backend & Database (Tuỳ chọn)")
        st.markdown(
            "Khởi chạy cụm MVP (`postgres` + `redis` + `backend` + `dashboard`) qua Docker Compose "
            "hoặc chạy trực tiếp bằng Uvicorn:"
        )
        st.code(
            "docker compose up -d --build\n"
            "# Hoặc chạy trực tiếp trên máy local:\n"
            "uvicorn backend.app.main:app --reload --port 8000",
            language="bash",
        )
        st.caption(
            f"Trạng thái hiện tại — ActivityWatch: `{aw_health.detail}` | "
            f"FastAPI Backend: `{api_health.detail}`"
        )


def render_live_telemetry_tab(
    aw_health: ConnectionHealth,
    api_health: ConnectionHealth,
    aw_url: str,
    backend_url: str,
    days_back: int,
    daily_study_goal: float,
    excluded_apps: list[str],
) -> None:
    """Render Tab 1: Real-time Personal Intelligence Overview from live sources."""
    if not aw_health.is_online and not api_health.is_online:
        render_onboarding_empty_state(aw_health, api_health)
        return

    df = pd.DataFrame()
    clean_stats: dict[str, Any] = {
        "excluded_events": 0,
        "afk_trimmed_minutes": 0.0,
    }

    if aw_health.is_online and aw_health.buckets:
        with st.spinner("Đang đồng bộ và làm sạch dữ liệu thực từ ActivityWatch..."):
            df, clean_stats = fetch_live_activitywatch_dataframe(
                aw_url=aw_url,
                buckets=aw_health.buckets,
                days_back=days_back,
                excluded_apps=excluded_apps,
            )

    if df.empty:
        today_str = datetime.now(ZoneInfo(DEFAULT_TIMEZONE)).date().isoformat()
        backend_metrics = (
            fetch_backend_daily_metrics(backend_url, today_str) if api_health.is_online else None
        )
        if backend_metrics and backend_metrics.get("total_active_sec", 0) > 0:
            st.success(f"Đã tải số liệu tổng hợp ngày `{today_str}` từ FastAPI Backend.")
            st.json(backend_metrics)
        else:
            render_onboarding_empty_state(aw_health, api_health)
        return

    # Use primary window bucket events when available to prevent double-counting window + tab
    has_window_rows = (df["source"] == "window").any()
    primary_df = df[df["source"] == "window"].copy() if has_window_rows else df.copy()

    total_active_hours = primary_df["active_duration_sec"].sum() / 3600.0
    productive_mask = primary_df["category"].isin(["Coding", "Education", "Productivity"])
    study_hours = primary_df.loc[productive_mask, "active_duration_sec"].sum() / 3600.0
    social_hours = (
        primary_df.loc[primary_df["category"] == "Social Media", "active_duration_sec"].sum()
        / 3600.0
    )

    # Estimate focus session continuity & context-switching interruptions from real sequence
    cat_series = primary_df["category"].tolist()
    interruptions = sum(
        1
        for idx in range(1, len(cat_series))
        if cat_series[idx] == "Social Media"
        and cat_series[idx - 1] in ("Coding", "Education", "Productivity")
    )
    productive_blocks = primary_df.loc[productive_mask, "active_minutes"]
    avg_session_min = float(productive_blocks.mean()) if not productive_blocks.empty else 0.0

    scaled_goal = daily_study_goal * max(1, primary_df["date"].nunique())
    live_score = compute_focus_score(
        study_hours=study_hours,
        study_goal_hours=scaled_goal,
        avg_session_min=max(avg_session_min, min(study_hours * 60.0, 45.0)),
        social_media_hours=social_hours,
        interruption_count=interruptions,
        completed_goals=1 if study_hours >= scaled_goal else 0,
        total_goals=1,
    )

    # Peak Focus Window
    prod_by_hour = (
        primary_df.loc[productive_mask]
        .groupby("hour", as_index=False)["active_minutes"]
        .sum()
        .sort_values("active_minutes", ascending=False)
    )
    if not prod_by_hour.empty:
        best_h = int(prod_by_hour.iloc[0]["hour"])
        peak_window_str = f"{best_h:02d}:00 – {(best_h + 1) % 24:02d}:00"
    else:
        peak_window_str = "Chưa đủ phiên học"

    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    kpi1.metric(
        "Giờ Học & Code Thực Tế",
        f"{study_hours:.2f} giờ",
        delta=f"Mục tiêu: {scaled_goal:.1f}h",
    )
    kpi2.metric(
        "Live Focus Score",
        f"{live_score.total_score:.1f} / 100",
        delta=live_score.band_label,
    )
    kpi3.metric(
        "Khung Giờ Vàng (Peak Focus)",
        peak_window_str,
        delta=f"Tổng hoạt động: {total_active_hours:.2f}h",
    )
    kpi4.metric(
        "Thời Gian Đã Lọc True-AFK",
        f"{clean_stats['afk_trimmed_minutes']:.1f} phút",
        delta=f"{interruptions} lần xao nhãng MXH",
    )

    col_left, col_right = st.columns([1.05, 1.35])

    with col_left:
        st.subheader("Phân Bổ Danh Mục Hoạt Động (Dữ liệu Thực)")
        cat_summary = (
            primary_df.groupby("category", as_index=False)["active_minutes"]
            .sum()
            .sort_values("active_minutes", ascending=False)
        )
        fig_donut = px.pie(
            cat_summary,
            names="category",
            values="active_minutes",
            hole=0.52,
            color="category",
            color_discrete_map=CATEGORY_COLORS,
        )
        fig_donut.update_traces(textinfo="percent+label")
        fig_donut.update_layout(margin=dict(t=20, b=20, l=10, r=10), height=340, showlegend=False)
        st.plotly_chart(fig_donut, use_container_width=True)

    with col_right:
        st.subheader("Phân Bố Hoạt Động Theo Khung Giờ Trong Ngày")
        hourly_summary = (
            primary_df.groupby(["hour", "category"], as_index=False)["active_minutes"].sum()
        )
        fig_hourly = px.bar(
            hourly_summary,
            x="hour",
            y="active_minutes",
            color="category",
            color_discrete_map=CATEGORY_COLORS,
            labels={"hour": "Giờ trong ngày (0h–23h)", "active_minutes": "Số phút thực tế"},
        )
        fig_hourly.update_layout(
            barmode="stack",
            xaxis=dict(tickmode="linear", tick0=0, dtick=2),
            margin=dict(t=20, b=20, l=10, r=10),
            height=340,
            legend_title_text="Danh mục",
        )
        st.plotly_chart(fig_hourly, use_container_width=True)

    # 7x24 Study & Coding Heatmap
    st.subheader("Bản Đồ Nhiệt Học Tập & Lập Trình (7 Ngày × 24 Giờ)")
    weekday_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    heatmap_matrix = np.zeros((7, 24), dtype=float)
    prod_subset = primary_df.loc[productive_mask]
    for _, row in prod_subset.iterrows():
        heatmap_matrix[int(row["weekday_idx"]), int(row["hour"])] += float(row["active_minutes"])

    fig_heat = go.Figure(
        data=go.Heatmap(
            z=np.round(heatmap_matrix, 1),
            x=[f"{h:02d}h" for h in range(24)],
            y=weekday_labels,
            colorscale="YlGnBu",
            colorbar=dict(title="Phút"),
        )
    )
    fig_heat.update_layout(margin=dict(t=20, b=20, l=20, r=20), height=290)
    st.plotly_chart(fig_heat, use_container_width=True)

    # Non-causal Evidence-Grounded Insight Card
    st.subheader("Nhận Định Thống Kê Có Kiểm Chứng (Correlation ≠ Causation)")
    if len(primary_df) >= 5:
        top_apps = (
            primary_df.groupby("app", as_index=False)["active_minutes"]
            .sum()
            .sort_values("active_minutes", ascending=False)
            .head(3)
        )
        top_app_text = ", ".join(
            f"**{r['app']}** ({r['active_minutes']:.1f} phút)" for _, r in top_apps.iterrows()
        )
        st.success(
            f"**Quan sát thực nghiệm ({len(primary_df)} sự kiện hợp lệ):** "
            f"Top ứng dụng chiếm thời lượng cao nhất: {top_app_text}. "
            f"Khung giờ tập trung cao nhất ghi nhận tại **{peak_window_str}**. "
            f"*(Lưu ý khoa học: Thống kê mô tả mối tương quan quan sát được trên thiết bị, "
            f"không khẳng định quan hệ nhân quả tuyệt đối.)*"
        )

    with st.expander("Xem bảng sự kiện thực đã qua bộ lọc quyền riêng tư (Top 50 gần nhất)"):
        display_cols = [
            "start_local",
            "source",
            "app",
            "title",
            "category",
            "active_minutes",
        ]
        st.dataframe(
            primary_df[display_cols].sort_values("start_local", ascending=False).head(50),
            use_container_width=True,
        )


def render_focus_score_simulator_tab() -> None:
    """
    Render Tab 2: Interactive Mathematical Focus Score Formula Explorer.
    Explicitly labeled as a mathematical formula simulator (never presented as user logs).
    """
    st.warning(
        "🧮 **Trình Khám Phá Công Thức Toán Học (Interactive Mathematical Formula Simulator):** "
        "Tab này dùng để kiểm thử độ nhạy toán học của hàm **Focus Score (0–100)** khi điều chỉnh "
        "các biến hành vi và bộ trọng số chuẩn **35% / 30% / 20% / 15%**. "
        "Mọi con số dưới đây do bạn trực tiếp kéo thanh trượt — không phải nhật ký người dùng."
    )

    st.latex(
        r"\text{FocusScore} = w_1 S_{\text{study}} + w_2 S_{\text{continuity}} "
        r"+ w_3 S_{\text{discipline}} + w_4 S_{\text{goals}} \in [0, 100]"
    )

    col_inputs, col_weights = st.columns([1.25, 1.0])

    with col_inputs:
        st.markdown("#### 1. Biến Hành Vi Đầu Vào (Behavioral Parameters)")
        sim_study_hours = st.slider(
            "Giờ học tập & lập trình thực tế trong ngày (giờ)",
            min_value=0.0,
            max_value=14.0,
            value=4.5,
            step=0.25,
        )
        sim_study_goal = st.slider(
            "Mục tiêu giờ học trong ngày (giờ)",
            min_value=0.5,
            max_value=12.0,
            value=5.0,
            step=0.5,
        )
        sim_avg_session = st.slider(
            "Thời lượng trung bình mỗi phiên Deep Work liên tục (phút)",
            min_value=5,
            max_value=120,
            value=42,
            step=5,
        )
        sim_social_hours = st.slider(
            "Thời lượng Mạng xã hội / Xao nhãng trong ngày (giờ)",
            min_value=0.0,
            max_value=10.0,
            value=1.0,
            step=0.25,
        )
        sim_interruptions = st.slider(
            "Số lần chuyển ngữ cảnh sang MXH khi đang học (lần)",
            min_value=0,
            max_value=40,
            value=4,
            step=1,
        )
        goal_c1, goal_c2 = st.columns(2)
        sim_total_goals = goal_c1.number_input("Tổng mục tiêu ngày", min_value=1, max_value=20, value=4)
        sim_done_goals = goal_c2.number_input(
            "Số mục tiêu hoàn thành",
            min_value=0,
            max_value=int(sim_total_goals),
            value=min(3, int(sim_total_goals)),
        )

    with col_weights:
        st.markdown("#### 2. Bộ Trọng Số 4 Trụ Cột (Mặc định: 35% / 30% / 20% / 15%)")
        w1_pct = st.slider(
            "w1 — Đạt mục tiêu giờ học (Mặc định 35%)",
            min_value=0,
            max_value=100,
            value=35,
            step=5,
        )
        w2_pct = st.slider(
            "w2 — Độ liền mạch phiên Deep Work (Mặc định 30%)",
            min_value=0,
            max_value=100,
            value=30,
            step=5,
        )
        w3_pct = st.slider(
            "w3 — Kỷ luật chống xao nhãng & chuyển tab (Mặc định 20%)",
            min_value=0,
            max_value=100,
            value=20,
            step=5,
        )
        w4_pct = st.slider(
            "w4 — Tỷ lệ hoàn thành đầu việc ngày (Mặc định 15%)",
            min_value=0,
            max_value=100,
            value=15,
            step=5,
        )
        raw_pct_sum = w1_pct + w2_pct + w3_pct + w4_pct
        if raw_pct_sum != 100:
            st.caption(
                f"Tổng trọng số thô = **{raw_pct_sum}%** → Hệ thống tự động chuẩn hoá tuyến tính "
                f"($w_i / \\sum w$) để đảm bảo miền giá trị luôn thuộc $[0, 100]$."
            )
        else:
            st.caption("Tổng trọng số chuẩn xác = **100%** (Chuẩn thiết kế V1.0).")

    result = compute_focus_score(
        study_hours=sim_study_hours,
        study_goal_hours=sim_study_goal,
        avg_session_min=float(sim_avg_session),
        social_media_hours=sim_social_hours,
        interruption_count=sim_interruptions,
        completed_goals=int(sim_done_goals),
        total_goals=int(sim_total_goals),
        weights=(w1_pct / 100.0, w2_pct / 100.0, w3_pct / 100.0, w4_pct / 100.0),
    )

    viz_left, viz_right = st.columns([1.0, 1.2])
    with viz_left:
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=result.total_score,
                title={"text": f"Focus Score — {result.band_label}"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": result.band_color},
                    "steps": [
                        {"range": [0, 50], "color": "#FEE2E2"},
                        {"range": [50, 70], "color": "#FEF3C7"},
                        {"range": [70, 85], "color": "#DBEAFE"},
                        {"range": [85, 100], "color": "#D1FAE5"},
                    ],
                },
            )
        )
        fig_gauge.update_layout(height=310, margin=dict(t=40, b=10, l=20, r=20))
        st.plotly_chart(fig_gauge, use_container_width=True)

    with viz_right:
        nw = result.normalized_weights
        breakdown_df = pd.DataFrame(
            [
                {
                    "Trụ cột": f"1. Giờ học ({nw[0] * 100:.0f}%)",
                    "Điểm thành phần (0-100)": result.study_subscore,
                    "Đóng góp điểm tổng": round(nw[0] * result.study_subscore, 2),
                },
                {
                    "Trụ cột": f"2. Phiên liền mạch ({nw[1] * 100:.0f}%)",
                    "Điểm thành phần (0-100)": result.continuity_subscore,
                    "Đóng góp điểm tổng": round(nw[1] * result.continuity_subscore, 2),
                },
                {
                    "Trụ cột": f"3. Chống xao nhãng ({nw[2] * 100:.0f}%)",
                    "Điểm thành phần (0-100)": result.discipline_subscore,
                    "Đóng góp điểm tổng": round(nw[2] * result.discipline_subscore, 2),
                },
                {
                    "Trụ cột": f"4. Hoàn thành Goal ({nw[3] * 100:.0f}%)",
                    "Điểm thành phần (0-100)": result.goal_subscore,
                    "Đóng góp điểm tổng": round(nw[3] * result.goal_subscore, 2),
                },
            ]
        )
        fig_bar = px.bar(
            breakdown_df,
            x="Đóng góp điểm tổng",
            y="Trụ cột",
            orientation="h",
            text="Đóng góp điểm tổng",
            color="Điểm thành phần (0-100)",
            color_continuous_scale="Tealgrn",
            range_color=[0, 100],
        )
        fig_bar.update_layout(height=310, margin=dict(t=25, b=10, l=10, r=10))
        st.plotly_chart(fig_bar, use_container_width=True)

    # Sensitivity curve across interruption counts
    st.markdown("#### 3. Đường Cong Độ Nhạy Theo Số Lần Ngắt Quãng (Sensitivity Analysis)")
    interruption_grid = list(range(0, 31, 2))
    curve_scores = [
        compute_focus_score(
            study_hours=sim_study_hours,
            study_goal_hours=sim_study_goal,
            avg_session_min=float(sim_avg_session),
            social_media_hours=sim_social_hours,
            interruption_count=cnt,
            completed_goals=int(sim_done_goals),
            total_goals=int(sim_total_goals),
            weights=(w1_pct / 100.0, w2_pct / 100.0, w3_pct / 100.0, w4_pct / 100.0),
        ).total_score
        for cnt in interruption_grid
    ]
    curve_df = pd.DataFrame(
        {"Số lần chuyển ngữ cảnh sang MXH": interruption_grid, "Focus Score dự kiến": curve_scores}
    )
    fig_curve = px.line(
        curve_df,
        x="Số lần chuyển ngữ cảnh sang MXH",
        y="Focus Score dự kiến",
        markers=True,
    )
    fig_curve.update_yaxes(range=[0, 105])
    fig_curve.update_layout(height=260, margin=dict(t=15, b=15, l=10, r=10))
    st.plotly_chart(fig_curve, use_container_width=True)


def render_privacy_and_health_tab(
    aw_health: ConnectionHealth,
    api_health: ConnectionHealth,
    excluded_apps: list[str],
) -> None:
    """Render Tab 3: Privacy-First Controls & Data Health Inspector."""
    st.subheader("Trạng Thái Kết Nối Hạ Tầng Thời Gian Thực")
    health_rows = [
        {
            "Thành phần": aw_health.name,
            "Endpoint": aw_health.endpoint,
            "Trạng thái": "🟢 Online" if aw_health.is_online else "⚪ Offline",
            "Độ trễ (ms)": aw_health.latency_ms if aw_health.latency_ms is not None else "—",
            "Chi tiết": aw_health.detail,
        },
        {
            "Thành phần": api_health.name,
            "Endpoint": api_health.endpoint,
            "Trạng thái": "🟢 Online" if api_health.is_online else "⚪ Offline",
            "Độ trễ (ms)": api_health.latency_ms if api_health.latency_ms is not None else "—",
            "Chi tiết": api_health.detail,
        },
        {
            "Thành phần": "PostgreSQL DSN Configuration",
            "Endpoint": "Configured via DATABASE_URL" if DEFAULT_DATABASE_URL else "Not set (.env)",
            "Trạng thái": "🟢 Configured" if DEFAULT_DATABASE_URL else "⚪ Local-Only Mode",
            "Độ trễ (ms)": "—",
            "Chi tiết": "12-table OLTP/Gold schema (`backend/sql/schema.sql`)",
        },
    ]
    st.table(pd.DataFrame(health_rows))

    if aw_health.buckets:
        st.markdown("**Các Bucket ActivityWatch thực tế phát hiện trên máy:**")
        st.code("\n".join(aw_health.buckets), language="text")

    st.divider()
    col_p1, col_p2 = st.columns(2)

    with col_p1:
        st.subheader("Danh Sách Ứng Dụng Loại Trừ Cục Bộ (Zero-Sync Blacklist)")
        st.markdown(
            "Mọi cửa sổ thuộc các ứng dụng quản lý mật khẩu, ngân hàng hoặc định danh dưới đây "
            "bị loại bỏ **ngay tại client** trước khi phân tích hoặc đồng bộ:"
        )
        st.write(excluded_apps)
        st.markdown(
            "- **Không ghi phím (Zero Keylogging)**\n"
            "- **Không chụp màn hình (Zero Screenshots)**\n"
            "- **Không đọc nội dung tin nhắn hay mật khẩu**\n"
            "- **Hỗ trợ xuất toàn bộ dữ liệu (`/api/v1/privacy/export`) & xoá vĩnh viễn (`/api/v1/privacy/erase-user-data`)**"
        )

    with col_p2:
        st.subheader("Kiểm Thử Bộ Lọc Ẩn Danh PII & Token Trực Tiếp")
        sample_input = st.text_input(
            "Nhập thử một tiêu đề cửa sổ hoặc URL chứa token/email để kiểm tra bộ lọc:",
            value="https://app.example.com/callback?access_token=secret123&course=ml_101 - user@university.edu.vn",
        )
        scrubbed_output = scrub_sensitive_text(sample_input)
        st.markdown("**Kết quả sau khi qua `scrub_sensitive_text()`:**")
        st.code(scrubbed_output, language="text")


# -----------------------------------------------------------------------------
# Main Application Entrypoint
# -----------------------------------------------------------------------------
def main() -> None:
    """Configure page layout, sidebar controls, and top-level navigation tabs."""
    st.set_page_config(
        page_title="LifeAnalytics — Personal Data Intelligence",
        page_icon="📊",
        layout="wide",
    )

    st.title("📊 LifeAnalytics — Understand Your Life Through Data")
    st.caption(
        "Nền tảng Phân tích Dữ liệu Hành vi Cá nhân ưu tiên Quyền riêng tư (Local-First & Privacy-First)"
    )

    with st.sidebar:
        st.header("⚙️ Kết Nối Nguồn Dữ Liệu Thực")
        aw_url_input = st.text_input("ActivityWatch API URL", value=DEFAULT_AW_URL).rstrip("/")
        backend_url_input = st.text_input("FastAPI Backend URL", value=DEFAULT_BACKEND_URL).rstrip("/")
        days_back = st.selectbox(
            "Khoảng thời gian truy vấn thực tế",
            options=[1, 7, 14, 30],
            index=1,
            format_func=lambda d: "Hôm nay (1 ngày)" if d == 1 else f"{d} ngày gần nhất",
        )
        daily_study_goal = st.slider(
            "Mục tiêu Học & Code mỗi ngày (giờ)",
            min_value=1.0,
            max_value=12.0,
            value=4.0,
            step=0.5,
        )
        excluded_raw = st.text_area(
            "Ứng dụng loại trừ riêng tư (phân tách dấu phẩy)",
            value=", ".join(DEFAULT_EXCLUDED_APPS),
            height=90,
        )
        excluded_apps = [item.strip() for item in excluded_raw.split(",") if item.strip()]
        st.button("🔄 Làm mới kết nối", use_container_width=True)

        aw_health = check_activitywatch_health(aw_url_input)
        api_health = check_backend_health(backend_url_input)

        st.divider()
        st.markdown("**Trạng thái kết nối trực tiếp:**")
        st.write(
            f"- ActivityWatch: {'🟢 Đang chạy' if aw_health.is_online else '⚪ Chưa bật'}"
        )
        st.write(
            f"- FastAPI Backend: {'🟢 Đang chạy' if api_health.is_online else '⚪ Chưa bật'}"
        )

    tab_live, tab_simulator, tab_privacy = st.tabs(
        [
            "📡 Dữ Liệu Thực Thời Gian Thực (Live Telemetry)",
            "🧮 Mô Phỏng Công Thức Focus Score (Formula Explorer)",
            "🛡️ Quyền Riêng Tư & Sức Khoẻ Dữ Liệu (Privacy & QA)",
        ]
    )

    with tab_live:
        render_live_telemetry_tab(
            aw_health=aw_health,
            api_health=api_health,
            aw_url=aw_url_input,
            backend_url=backend_url_input,
            days_back=int(days_back),
            daily_study_goal=daily_study_goal,
            excluded_apps=excluded_apps,
        )

    with tab_simulator:
        render_focus_score_simulator_tab()

    with tab_privacy:
        render_privacy_and_health_tab(
            aw_health=aw_health,
            api_health=api_health,
            excluded_apps=excluded_apps,
        )


if __name__ == "__main__":
    main()
