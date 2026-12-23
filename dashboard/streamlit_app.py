"""
LifeAnalytics — Daylight Chronometer Deep Work Studio (`@st.fragment(run_every=2)`).

1. 3 intuitive daily-use tabs: Hôm nay · Phân tích & Cố vấn AI · Thiết bị & Quy tắc chặn.
2. Silent backend auto-wake for cold-start cloud deployments + zero-jargon copy.
3. Visible & removable blocklist chips (`✕`), inline 1-click activity scoring, and 2-minute snooze.
4. Optional Research / Demo toggle in Sidebar for Focus Score Simulator & PII Inspector.
"""

from __future__ import annotations

import html
import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.persistence import load_local_env_files  # noqa: E402
from backend.app.privacy import sanitize_text  # noqa: E402
from data_pipeline.cleaning.afk_cleaner import clean_web_events  # noqa: E402
from data_pipeline.collector.web_sources_client import (  # noqa: E402
    fetch_github_coding_events,
    normalize_web_focus_session,
    parse_calendar_ics,
    parse_study_csv,
)
from ml_engine.analytics.behavioral_analytics import (  # noqa: E402
    build_multiday_trend,
    compute_real_avg_session_min,
    extract_context_transitions,
)
from ml_engine.analytics.web_stats import (  # noqa: E402
    build_7x24_study_heatmap,
    summarize_web_behavior,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights  # noqa: E402
from ml_engine.openai_service import DEFAULT_BLOCKED_DOMAINS, VALID_CATEGORIES, OpenAIStudyCoach  # noqa: E402
from ml_engine.scoring.focus_score import (  # noqa: E402
    calculate_focus_score,
    calculate_productivity_pulse,
)
from web_workspace.focus_room import build_focus_room_html  # noqa: E402

if "pytest" not in sys.modules:
    load_local_env_files()


def resolve_config_value(key: str, default: str = "") -> str:
    """Resolve configuration from process env first, then Streamlit Secrets."""
    env_val = os.getenv(key, "").strip()
    if env_val:
        return env_val
    try:
        secret_val = str(st.secrets.get(key, "")).strip()
        if secret_val:
            return secret_val
    except Exception:
        pass
    return default


DEFAULT_BACKEND_URL = resolve_config_value("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
LIFE_API_KEY = resolve_config_value("LIFE_API_KEY", "")

_http = requests.Session()
if LIFE_API_KEY:
    _http.headers["X-API-Key"] = LIFE_API_KEY
DEFAULT_TIMEZONE = resolve_config_value("TIMEZONE", "Asia/Ho_Chi_Minh")
DEFAULT_OPENAI_MODEL = resolve_config_value("OPENAI_MODEL", "gpt-4o-mini")
MACOS_DOWNLOAD_URL = resolve_config_value(
    "MACOS_DOWNLOAD_URL",
    "https://github.com/hungdata/LifeAnalytics/releases/latest/download/LifeAnalytics-macOS.zip",
)
WINDOWS_DOWNLOAD_URL = resolve_config_value(
    "WINDOWS_DOWNLOAD_URL",
    "https://github.com/hungdata/LifeAnalytics/releases/latest/download/LifeAnalytics-Windows.zip",
)
EXTENSION_DOWNLOAD_URL = resolve_config_value(
    "EXTENSION_DOWNLOAD_URL",
    "https://github.com/hungdata/LifeAnalytics/releases/latest/download/LifeAnalytics-Chrome-Extension.zip",
)
DEFAULT_SAFE_RETURN_URL = "https://www.google.com"
DASHBOARD_ASSETS_DIR = REPO_ROOT / "dashboard" / "assets"
PROMO_VIDEO_PATH = DASHBOARD_ASSETS_DIR / "lifeanalytics_promo.mp4"
PROMO_POSTER_PATH = DASHBOARD_ASSETS_DIR / "lifeanalytics_promo_poster.jpg"

LEVEL_ACCENT: dict[int, tuple[str, str, str]] = {
    2: ("#1D63ED", "#EDF4FF", "#1549B8"),
    1: ("#138A63", "#E8F7F1", "#0B6B4C"),
    0: ("#64748B", "#EEF4FA", "#334155"),
    -1: ("#C97A16", "#FEF3C7", "#92400E"),
    -2: ("#D92D4B", "#FFF0F3", "#A61B38"),
}

CATEGORY_VI: dict[str, str] = {
    "Coding": "Lập trình",
    "Education": "Học tập",
    "Productivity": "Hiệu suất",
    "Neutral": "Trung tính",
    "Personal": "Cá nhân",
    "Social Media": "Mạng xã hội",
    "Entertainment": "Giải trí",
    "Other": "Khác",
}

PULSE_BAND_VI: dict[str, str] = {
    "Very Productive": "Tập trung cao",
    "Productive": "Hiệu quả",
    "Neutral": "Trung tính",
    "Distracted": "Đang phân tán",
    "Chưa ghi nhận": "Chưa ghi nhận",
}

PACE_VI: dict[str, str] = {
    "Goal met!": "Đạt mục tiêu ngày",
    "On pace": "Đúng tiến độ",
    "Tight pace": "Cần tăng nhịp",
}

SOURCE_VI: dict[str, str] = {
    "macos_native_app": "Menu Bar macOS",
    "windows_native_app": "Windows Native App",
    "desktop_agent": "Desktop Agent",
    "browser_extension": "Tiện ích trình duyệt",
    "web_focus_room": "Phòng tập trung Web",
    "github_web": "GitHub",
    "calendar_ics": "Lịch .ics",
    "csv_upload": "Tệp .csv",
}

LEVEL_LABELS_VI: dict[int, str] = {
    2: "Rất tập trung (+2)",
    1: "Hiệu quả (+1)",
    0: "Trung tính (0)",
    -1: "Xao nhãng nhẹ (-1)",
    -2: "Gây đứt mạch (-2)",
}

WEEKDAY_VI: dict[int, str] = {
    0: "Thứ Hai",
    1: "Thứ Ba",
    2: "Thứ Tư",
    3: "Thứ Năm",
    4: "Thứ Sáu",
    5: "Thứ Bảy",
    6: "Chủ Nhật",
}


def vi_category(raw: Any) -> str:
    s = str(raw or "Neutral")
    return CATEGORY_VI.get(s, s)


def vi_pulse_band(raw: Any) -> str:
    s = str(raw or "Chưa ghi nhận")
    return PULSE_BAND_VI.get(s, s)


def vi_pace(raw: Any) -> str:
    s = str(raw or "On pace")
    return PACE_VI.get(s, s)


def vi_source(raw: Any) -> str:
    s = str(raw or "")
    return SOURCE_VI.get(s, s or "Thiết bị trực tiếp")


def vi_provider(raw: Any) -> str:
    s = str(raw or "")
    return "Gợi ý từ Trợ lý AI" if s.startswith("openai") else "Ghi chú nhịp làm việc"


AI_QUOTA_BUCKET_SPECS: tuple[tuple[str, str, int], ...] = (
    ("live_nudge", "Gợi ý live", 40),
    ("heartbeat_classify", "Phân loại heartbeat", 100),
    ("insights", "Insights tổng quan", 100),
    ("youtube_classify", "Phân loại YouTube", 100),
)


def _safe_quota_int(value: Any, fallback: int) -> int:
    if value is None:
        return fallback
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _quota_bucket_counts(
    q_info: dict[str, Any] | None,
    bucket: str,
    default_limit: int = 100,
    legacy_default_limit: int = 40,
) -> tuple[int, int] | None:
    if not isinstance(q_info, dict) or not q_info:
        return None
    buckets = q_info.get("buckets")
    if isinstance(buckets, dict):
        entry = buckets.get(bucket)
        if isinstance(entry, dict):
            return (
                _safe_quota_int(entry.get("remaining"), 0),
                _safe_quota_int(entry.get("daily_limit"), default_limit),
            )
    return (
        _safe_quota_int(q_info.get("remaining"), 0),
        _safe_quota_int(q_info.get("daily_limit"), legacy_default_limit),
    )


def get_ai_quota_sidebar_rows(q_info: dict[str, Any] | None) -> list[tuple[str, int, int]]:
    if not isinstance(q_info, dict) or not q_info:
        return []
    buckets = q_info.get("buckets")
    if not isinstance(buckets, dict):
        return []
    rows: list[tuple[str, int, int]] = []
    for key, label, default_limit in AI_QUOTA_BUCKET_SPECS:
        entry = buckets.get(key)
        if isinstance(entry, dict):
            rows.append(
                (
                    label,
                    _safe_quota_int(entry.get("remaining"), 0),
                    _safe_quota_int(entry.get("daily_limit"), default_limit),
                )
            )
    return rows


def render_insights_quota_caption(slot: Any, q_info: dict[str, Any] | None) -> None:
    counts = _quota_bucket_counts(q_info, "insights", default_limit=100, legacy_default_limit=40)
    if counts is not None:
        rem, lim = counts
        slot.caption(f"Còn **{rem}/{lim}** lượt phân tích hôm nay.")


def render_html(markup: str) -> None:
    """Render raw HTML/CSS in Streamlit without CommonMark 4-space code-block or blank-line splits."""
    compact = "\n".join(line.lstrip() for line in markup.splitlines() if line.strip())
    st.markdown(compact, unsafe_allow_html=True)


def inject_deepwork_studio_css() -> None:
    """Inject the Daylight Chronometer typographic, color, and architectural sheet system."""
    render_html(
        """
        <style>
          @import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap');
          :root {
            --dw-sans: "Be Vietnam Pro", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
            --dw-air: #F7FBFF;
            --dw-surface: #FFFFFF;
            --dw-well: #F8FAFC;
            --dw-stone: #EEF4FA;
            --dw-line: #E1EAF3;
            --dw-hairline: #ECF2F8;
            --dw-ink: #0E1E2E;
            --dw-muted: #5B6E82;
            --dw-cobalt: #1D63ED;
            --dw-cobalt-soft: #EDF4FF;
            --dw-emerald: #138A63;
            --dw-emerald-soft: #E8F7F1;
            --dw-ochre: #C97A16;
            --dw-rose: #D92D4B;
          }
          .stApp {
            background: var(--dw-air) !important;
            color: var(--dw-ink);
            font-family: var(--dw-sans);
            -webkit-font-smoothing: antialiased;
          }
          header[data-testid="stHeader"] {
            background: transparent !important;
          }
          [data-testid="stDeployButton"],
          .stAppDeployButton,
          #MainMenu,
          footer {
            display: none !important;
          }
          .block-container {
            max-width: 1140px !important;
            padding-top: 1.4rem !important;
            padding-bottom: 3.5rem !important;
          }
          section[data-testid="stSidebar"] {
            background: #F1F6FB !important;
            border-right: 1px solid var(--dw-line) !important;
          }
          section[data-testid="stSidebar"] .block-container {
            padding-top: 1.4rem !important;
          }
          div[data-testid="stTabs"] button[data-baseweb="tab"] {
            font-family: var(--dw-sans) !important;
            font-size: 13.5px !important;
            font-weight: 500 !important;
            color: var(--dw-muted) !important;
            padding: 10px 16px !important;
          }
          div[data-testid="stTabs"] button[data-baseweb="tab"][aria-selected="true"] {
            color: var(--dw-ink) !important;
            font-weight: 600 !important;
          }
          div.stButton > button[kind="primary"] {
            background-color: var(--dw-cobalt) !important;
            border: 1px solid var(--dw-cobalt) !important;
            color: #FFFFFF !important;
            border-radius: 9px !important;
            font-family: var(--dw-sans) !important;
            font-weight: 600 !important;
            font-size: 13.5px !important;
            padding: 0.56rem 1rem !important;
            box-shadow: none !important;
          }
          div.stButton > button[kind="primary"]:hover {
            background-color: #1752C9 !important;
            border-color: #1752C9 !important;
          }
          div.stButton > button[kind="secondary"] {
            background-color: var(--dw-surface) !important;
            border: 1px solid var(--dw-line) !important;
            color: var(--dw-ink) !important;
            border-radius: 8px !important;
            font-family: var(--dw-sans) !important;
            font-weight: 500 !important;
            font-size: 13px !important;
          }
          div.stButton > button[kind="secondary"]:hover {
            background-color: var(--dw-stone) !important;
          }
          div.stButton > button:focus-visible {
            outline: 2px solid var(--dw-cobalt) !important;
            outline-offset: 2px !important;
          }
          div[data-testid="stPlotlyChart"] {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 12px;
            padding: 6px 10px;
            overflow: hidden;
          }
          .dw-topbar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 16px;
            flex-wrap: wrap;
            padding-bottom: 14px;
            margin-bottom: 10px;
            border-bottom: 1px solid var(--dw-line);
          }
          .dw-brand-cluster {
            display: flex;
            align-items: center;
            gap: 11px;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-title,
          .dw-title {
            font-family: var(--dw-sans) !important;
            font-size: 20px !important;
            font-weight: 600 !important;
            letter-spacing: -0.02em !important;
            line-height: 1.1 !important;
            color: var(--dw-ink) !important;
            margin: 0 !important;
            padding: 0 !important;
          }
          .dw-date-sep {
            width: 1px;
            height: 14px;
            background: var(--dw-line);
          }
          .dw-date-lbl {
            font-size: 13px;
            font-weight: 500;
            color: var(--dw-muted);
          }
          .dw-meta-pills {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
            align-items: center;
          }
          .dw-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 7px;
            padding: 5px 11px;
            font-size: 12px;
            font-weight: 500;
            color: var(--dw-muted);
            font-variant-numeric: tabular-nums;
          }
          .dw-pill strong {
            color: var(--dw-ink);
            font-weight: 600;
          }
          .dw-sheet {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 14px;
            box-shadow: 0 2px 10px rgba(14, 30, 46, 0.03);
            overflow: hidden;
            margin-bottom: 14px;
          }
          .dw-hero-body {
            padding: 22px 26px 20px;
          }
          .dw-stream-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            flex-wrap: wrap;
            margin-bottom: 14px;
          }
          .dw-live-status {
            display: inline-flex;
            align-items: center;
            gap: 8px;
            font-size: 12.5px;
            font-weight: 500;
            color: var(--dw-muted);
          }
          .dw-live-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: var(--dw-emerald);
          }
          .dw-live-dot.idle {
            background: #94A3B8;
          }
          .dw-badge {
            display: inline-flex;
            align-items: center;
            padding: 4px 10px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 600;
          }
          .dw-chrono-grid {
            display: grid;
            grid-template-columns: auto 1px 1fr;
            gap: 24px;
            align-items: center;
          }
          .dw-chrono-sep {
            width: 1px;
            height: 54px;
            background: var(--dw-hairline);
          }
          .dw-streak {
            font-size: 42px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            letter-spacing: -0.035em;
            color: var(--dw-ink);
            line-height: 1;
          }
          .dw-streak-sub {
            font-size: 12px;
            color: var(--dw-muted);
            margin-top: 6px;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-horizon-app,
          .dw-horizon-app {
            font-family: var(--dw-sans) !important;
            font-size: 21px !important;
            font-weight: 600 !important;
            letter-spacing: -0.02em !important;
            color: var(--dw-ink) !important;
            margin: 0 0 4px !important;
            padding: 0 !important;
            line-height: 1.25 !important;
          }
          .dw-horizon-ctx {
            font-size: 13.5px;
            color: var(--dw-muted);
            margin: 0;
            max-width: 65ch;
            line-height: 1.5;
          }
          .dw-blocks-strip {
            margin-top: 18px;
            padding-top: 15px;
            border-top: 1px solid var(--dw-hairline);
          }
          .dw-goal-head {
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 8px 12px;
            font-size: 12.5px;
            font-weight: 500;
            color: var(--dw-muted);
            margin-bottom: 9px;
            font-variant-numeric: tabular-nums;
          }
          .dw-goal-head strong {
            color: var(--dw-ink);
            font-weight: 600;
            white-space: nowrap;
          }
          .dw-block-grid {
            display: grid;
            grid-template-columns: repeat(16, 1fr);
            gap: 5px;
          }
          .dw-block-cell {
            height: 10px;
            border-radius: 3px;
            background: var(--dw-stone);
            overflow: hidden;
          }
          .dw-block-fill {
            height: 100%;
            background: var(--dw-cobalt);
          }
          .dw-ledger {
            border-top: 1px solid var(--dw-line);
            background: var(--dw-well);
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
          }
          .dw-ledger-cell {
            padding: 15px 18px;
            border-left: 1px solid var(--dw-hairline);
          }
          .dw-ledger-cell:first-child {
            border-left: none;
            padding-left: 26px;
          }
          .dw-ledger-label {
            font-size: 12px;
            font-weight: 500;
            color: var(--dw-muted);
            margin-bottom: 4px;
          }
          .dw-ledger-value {
            font-size: 20px;
            font-weight: 600;
            color: var(--dw-ink);
            font-variant-numeric: tabular-nums;
            letter-spacing: -0.02em;
            line-height: 1.2;
          }
          .dw-ledger-note {
            font-size: 12px;
            font-weight: 500;
            color: var(--dw-emerald);
            margin-top: 4px;
            font-variant-numeric: tabular-nums;
          }
          .dw-ledger-note.warn {
            color: var(--dw-ochre);
          }
          .dw-ledger-note.neutral {
            color: var(--dw-muted);
          }
          .dw-note {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 11px;
            padding: 15px 18px;
            margin-bottom: 12px;
          }
          .dw-note-meta {
            font-size: 11.5px;
            font-weight: 500;
            color: var(--dw-muted);
            margin-bottom: 3px;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-note-title,
          .dw-note-title {
            font-family: var(--dw-sans) !important;
            font-size: 14.5px !important;
            font-weight: 600 !important;
            color: var(--dw-ink) !important;
            margin: 0 0 3px !important;
            padding: 0 !important;
            line-height: 1.35 !important;
          }
          .dw-note-body {
            font-size: 13px;
            color: var(--dw-muted);
            margin: 0;
            line-height: 1.5;
            max-width: 72ch;
          }
          .dw-analytics-sheet {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 14px;
            display: grid;
            grid-template-columns: 1.38fr 1fr;
            overflow: hidden;
            margin: 12px 0 18px;
          }
          .dw-panel-left {
            padding: 20px 24px;
          }
          .dw-panel-right {
            padding: 20px 24px;
            border-left: 1px solid var(--dw-line);
            background: var(--dw-well);
          }
          .dw-panel-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
            margin-bottom: 14px;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-panel-title,
          .dw-panel-title {
            font-family: var(--dw-sans) !important;
            font-size: 14.5px !important;
            font-weight: 600 !important;
            letter-spacing: -0.01em !important;
            line-height: 1.3 !important;
            color: var(--dw-ink) !important;
            margin: 0 !important;
            padding: 0 !important;
          }
          .dw-legend {
            display: flex;
            gap: 12px;
            font-size: 11.5px;
            color: var(--dw-muted);
          }
          .dw-leg-item {
            display: inline-flex;
            align-items: center;
            gap: 5px;
          }
          .dw-leg-dot {
            width: 8px;
            height: 8px;
            border-radius: 2px;
          }
          .dw-hourly-grid {
            display: grid;
            grid-template-columns: repeat(24, minmax(0, 1fr));
            gap: 5px;
            height: 118px;
            align-items: end;
          }
          .dw-hr-col {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: flex-end;
            gap: 6px;
            height: 100%;
          }
          .dw-hr-well {
            width: 100%;
            height: 92px;
            background: #F1F5FA;
            border-radius: 3px;
            display: flex;
            flex-direction: column-reverse;
            overflow: hidden;
          }
          .dw-hr-col.now .dw-hr-well {
            background: #EDF4FF;
            box-shadow: inset 0 0 0 1px #B8D0F8;
          }
          .dw-hr-lbl {
            font-size: 10px;
            color: var(--dw-muted);
            font-variant-numeric: tabular-nums;
            line-height: 1;
          }
          .dw-hr-col.now .dw-hr-lbl {
            color: var(--dw-cobalt);
            font-weight: 600;
          }
          .dw-spec-list {
            display: flex;
            flex-direction: column;
            gap: 11px;
          }
          .dw-spec-head {
            display: flex;
            justify-content: space-between;
            font-size: 12.5px;
            margin-bottom: 5px;
            font-variant-numeric: tabular-nums;
          }
          .dw-spec-head span:last-child {
            color: var(--dw-muted);
          }
          .dw-spec-track {
            height: 6px;
            border-radius: 3px;
            background: #E4ECF5;
            overflow: hidden;
          }
          .dw-spec-fill {
            height: 100%;
            border-radius: 3px;
          }
          .dw-calm-notice {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 12px;
            padding: 20px 24px;
            margin-bottom: 14px;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-calm-notice h3,
          .dw-calm-notice h3 {
            font-family: var(--dw-sans) !important;
            font-size: 16.5px !important;
            font-weight: 600 !important;
            color: var(--dw-ink) !important;
            margin: 0 0 6px !important;
            padding: 0 !important;
          }
          .dw-calm-notice p {
            font-size: 13.5px;
            color: var(--dw-muted);
            margin: 0;
            line-height: 1.55;
            max-width: 68ch;
          }
          .dw-sanctuary-wrap {
            max-width: 620px;
            margin: 42px auto 18px;
          }
          .dw-sanctuary-shield {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 16px;
            padding: 36px 34px;
            margin-bottom: 18px;
            text-align: left;
            box-shadow: 0 8px 28px rgba(14, 30, 46, 0.05);
          }
          .dw-sanctuary-pills {
            display: flex;
            gap: 8px;
            flex-wrap: wrap;
            margin-bottom: 16px;
          }
          .dw-sanctuary-tag {
            display: inline-block;
            background: var(--dw-cobalt-soft);
            color: #1549B8;
            font-size: 12px;
            font-weight: 600;
            padding: 4px 10px;
            border-radius: 6px;
            font-variant-numeric: tabular-nums;
          }
          .dw-sanctuary-tag.mint {
            background: var(--dw-emerald-soft);
            color: #0B6B4C;
          }
          .dw-sanctuary-tag.slate {
            background: var(--dw-stone);
            color: var(--dw-muted);
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-sanctuary-title,
          .dw-sanctuary-title {
            font-family: var(--dw-sans) !important;
            font-size: 26px !important;
            font-weight: 600 !important;
            letter-spacing: -0.02em !important;
            color: var(--dw-ink) !important;
            margin: 0 0 12px !important;
            padding: 0 !important;
            line-height: 1.28 !important;
          }
          .dw-sanctuary-body {
            font-size: 14.5px;
            color: var(--dw-muted);
            margin: 0 0 14px;
            max-width: 60ch;
            line-height: 1.6;
          }
          .dw-sanctuary-actions {
            margin-top: 24px;
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
          }
          .stApp [data-testid="stMarkdownContainer"] a.dw-sanctuary-cta,
          a.dw-sanctuary-cta {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 11px 20px;
            border-radius: 9px;
            background: var(--dw-cobalt);
            color: #FFFFFF !important;
            font-family: var(--dw-sans);
            font-weight: 600;
            font-size: 13.5px;
            text-decoration: none !important;
            transition: background-color 0.15s ease;
          }
          a.dw-sanctuary-cta:hover {
            background: #1752C9;
          }
          .stApp [data-testid="stMarkdownContainer"] a.dw-sanctuary-secondary,
          a.dw-sanctuary-secondary {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            padding: 11px 18px;
            border-radius: 9px;
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            color: var(--dw-ink) !important;
            font-family: var(--dw-sans);
            font-weight: 500;
            font-size: 13.5px;
            text-decoration: none !important;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-section-heading,
          .dw-section-heading {
            font-family: var(--dw-sans) !important;
            font-size: 16px !important;
            font-weight: 600 !important;
            letter-spacing: -0.01em !important;
            color: var(--dw-ink) !important;
            margin: 12px 0 8px !important;
            padding: 0 !important;
          }
          .dw-section-lead {
            font-size: 13.5px;
            color: var(--dw-muted);
            margin: 0 0 14px;
            max-width: 66ch;
            line-height: 1.55;
          }
          .dw-sim-result {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 12px;
            padding: 18px 22px;
            margin-top: 12px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
          }
          div[data-testid="stVideo"] {
            width: 100% !important;
          }
          div[data-testid="stVideo"] video {
            display: block !important;
            width: 100% !important;
            aspect-ratio: 16 / 9;
            object-fit: cover;
            border-radius: 10px !important;
            border: 1px solid var(--dw-line) !important;
            background: #0E1E2E !important;
          }
          .dw-video-copy {
            display: flex;
            flex-direction: column;
            gap: 8px;
            justify-content: center;
            height: 100%;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-video-title,
          .dw-video-title {
            font-family: var(--dw-sans) !important;
            font-size: 17px !important;
            font-weight: 600 !important;
            letter-spacing: -0.015em !important;
            color: var(--dw-ink) !important;
            margin: 0 !important;
            padding: 0 !important;
            line-height: 1.3 !important;
          }
          .dw-video-desc {
            font-size: 13.5px;
            color: var(--dw-muted);
            margin: 0;
            max-width: 62ch;
            line-height: 1.58;
          }
          @media (max-width: 1024px) {
            div[data-testid="stHorizontalBlock"]:has(> div[data-testid="stColumn"] .dw-video-copy) {
              flex-wrap: wrap !important;
              gap: 14px !important;
            }
            div[data-testid="stHorizontalBlock"]:has(> div[data-testid="stColumn"] .dw-video-copy) > div[data-testid="stColumn"] {
              flex: 1 1 100% !important;
              width: 100% !important;
              min-width: 100% !important;
            }
          }
          @media (max-width: 900px) {
            .dw-ledger {
              grid-template-columns: repeat(2, minmax(0, 1fr));
            }
            .dw-ledger-cell {
              border-bottom: 1px solid var(--dw-hairline);
              padding-left: 20px !important;
            }
            .dw-ledger-cell:last-child {
              grid-column: 1 / -1;
              border-left: none;
              border-bottom: none;
            }
            .dw-analytics-sheet {
              grid-template-columns: 1fr;
            }
            .dw-panel-right {
              border-left: none;
              border-top: 1px solid var(--dw-line);
            }
            .dw-chrono-grid {
              grid-template-columns: 1fr;
              gap: 12px;
            }
            .dw-chrono-sep {
              display: none;
            }
          }
          @media (max-width: 560px) {
            .dw-ledger {
              grid-template-columns: 1fr;
            }
            .dw-ledger-cell {
              border-left: none;
            }
            .dw-hourly-grid {
              gap: 3px;
            }
            .dw-hr-col.minor .dw-hr-lbl {
              visibility: hidden;
            }
          }
          @media (prefers-reduced-motion: reduce) {
            * {
              animation: none !important;
              transition: none !important;
            }
          }
        </style>
        """
    )


def style_daylight_figure(
    fig: go.Figure,
    height: int = 280,
    title_text: str | None = None,
    margin_right: int = 18,
) -> go.Figure:
    layout_kwargs: dict[str, Any] = dict(
        height=height,
        paper_bgcolor="rgba(255,255,255,1)",
        plot_bgcolor="rgba(255,255,255,1)",
        font=dict(
            family="Be Vietnam Pro, -apple-system, BlinkMacSystemFont, sans-serif",
            color="#0E1E2E",
            size=12,
        ),
        margin=dict(t=46, b=18, l=18, r=margin_right),
    )
    if title_text is not None:
        layout_kwargs["title"] = dict(
            text=title_text,
            x=0.01,
            font=dict(
                family="Be Vietnam Pro, -apple-system, BlinkMacSystemFont, sans-serif",
                color="#0E1E2E",
                size=15,
            ),
        )
    fig.update_layout(**layout_kwargs)
    return fig


def live_fragment(run_every_sec: int = 2) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    frag = getattr(st, "fragment", None)
    if callable(frag):
        return frag(run_every=run_every_sec)
    return lambda fn: fn


def resolve_server_openai_key() -> str:
    return resolve_config_value("OPENAI_API_KEY", "")


def fmt_duration(seconds: float) -> str:
    sec = int(round(max(0.0, seconds)))
    if sec < 60:
        return f"{sec}s"
    mins, rem_s = divmod(sec, 60)
    hrs, rem_m = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}h {rem_m:02d}m"
    return f"{mins}m {rem_s:02d}s"


def fmt_clock_hms(seconds: float) -> str:
    sec = int(round(max(0.0, seconds)))
    hrs, rem = divmod(sec, 3600)
    mins, rem_s = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{rem_s:02d}"


def build_16_blocks_html(focus_sec: float, goal_hours: float) -> str:
    block_sec = max(60.0, (goal_hours * 3600.0) / 16.0)
    cells: list[str] = []
    for idx in range(16):
        rem = max(0.0, focus_sec - idx * block_sec)
        pct = min(100.0, (rem / block_sec) * 100.0)
        cells.append(
            f'<div class="dw-block-cell"><div class="dw-block-fill" style="width:{pct:.0f}%;"></div></div>'
        )
    return "".join(cells)


def build_24h_rhythm_and_spectrum_html(today: dict[str, Any]) -> str:
    now_hr = datetime.now(ZoneInfo(DEFAULT_TIMEZONE)).hour
    bucket_map = {int(b.get("hour", 0)): b for b in (today.get("hourly_buckets") or [])}
    cols_html: list[str] = []
    for hr in range(24):
        b = bucket_map.get(hr, {})
        f_min = float(b.get("focus_min") or 0.0)
        n_min = float(b.get("neutral_min") or 0.0)
        d_min = float(b.get("distracting_min") or 0.0)
        f_pct = min(100.0, (f_min / 60.0) * 100.0)
        n_pct = min(100.0 - f_pct, (n_min / 60.0) * 100.0)
        d_pct = min(100.0 - f_pct - n_pct, (d_min / 60.0) * 100.0)
        is_tick = (hr % 3 == 0 or hr == 23) and abs(hr - now_hr) > 1
        show_lbl = (hr == now_hr) or is_tick
        is_minor = hr != now_hr and (hr % 6 != 0)
        cls_parts = ["dw-hr-col"]
        if hr == now_hr:
            cls_parts.append("now")
        elif is_minor:
            cls_parts.append("minor")
        cls = " ".join(cls_parts)
        lbl = f"{hr:02d}h" if show_lbl else "&nbsp;"
        tip = html.escape(f"{hr:02d}:00: Tập trung {f_min:.0f}p, Xao nhãng {d_min:.0f}p")
        cols_html.append(
            f'<div class="{cls}" title="{tip}">'
            f'<div class="dw-hr-well">'
            f'<div style="height:{f_pct:.1f}%;background:#1D63ED;width:100%;"></div>'
            f'<div style="height:{n_pct:.1f}%;background:#94A3B8;width:100%;"></div>'
            f'<div style="height:{d_pct:.1f}%;background:#D92D4B;width:100%;"></div>'
            f"</div>"
            f'<span class="dw-hr-lbl">{lbl}</span>'
            f"</div>"
        )

    fl = today.get("five_level_breakdown") or {}
    total_sec = max(1.0, float(today.get("total_active_sec") or 0.0))
    levels = [
        ("Tập trung sâu", float(fl.get("level_plus_2_sec") or 0.0), "#1D63ED"),
        ("Hiệu quả", float(fl.get("level_plus_1_sec") or 0.0), "#138A63"),
        ("Trung tính", float(fl.get("level_0_sec") or 0.0), "#94A3B8"),
        ("Trò chuyện & tin tức", float(fl.get("level_minus_1_sec") or 0.0), "#C97A16"),
        ("Giải trí & mạng xã hội", float(fl.get("level_minus_2_sec") or 0.0), "#D92D4B"),
    ]
    spec_rows: list[str] = []
    for lbl, sec, col in levels:
        pct = min(100.0, (sec / total_sec) * 100.0) if float(today.get("total_active_sec") or 0.0) > 0 else 0.0
        spec_rows.append(
            f"<div>"
            f'<div class="dw-spec-head"><span>{lbl}</span><span>{fmt_duration(sec)} ({pct:.0f}%)</span></div>'
            f'<div class="dw-spec-track"><div class="dw-spec-fill" style="width:{pct:.1f}%;background:{col};"></div></div>'
            f"</div>"
        )

    return f"""
    <div class="dw-analytics-sheet">
      <div class="dw-panel-left">
        <div class="dw-panel-head">
          <h3 class="dw-panel-title">Nhịp hoạt động 24 giờ hôm nay</h3>
          <div class="dw-legend">
            <span class="dw-leg-item"><span class="dw-leg-dot" style="background:#1D63ED;"></span>Tập trung</span>
            <span class="dw-leg-item"><span class="dw-leg-dot" style="background:#94A3B8;"></span>Trung tính</span>
            <span class="dw-leg-item"><span class="dw-leg-dot" style="background:#D92D4B;"></span>Xao nhãng</span>
          </div>
        </div>
        <div class="dw-hourly-grid">{"".join(cols_html)}</div>
      </div>
      <div class="dw-panel-right">
        <div class="dw-panel-head">
          <h3 class="dw-panel-title">Phân bổ 5 mức tập trung</h3>
        </div>
        <div class="dw-spec-list">{"".join(spec_rows)}</div>
      </div>
    </div>
    """


def init_state() -> None:
    if "web_events" not in st.session_state:
        st.session_state["web_events"] = []
    if "last_ai_insight" not in st.session_state:
        st.session_state["last_ai_insight"] = None


def _set_backend_error(kind: str) -> None:
    try:
        st.session_state["last_backend_error"] = kind
    except Exception:
        pass


def _is_remote_backend(backend_url: str) -> bool:
    return ("127.0.0.1" not in backend_url) and ("localhost" not in backend_url)


def auto_wake_remote_backend(backend_url: str) -> bool:
    """Silently wake a sleeping remote backend via `/health` without forcing manual clicks."""
    if not _is_remote_backend(backend_url):
        return False
    for attempt_timeout in (15.0, 25.0):
        try:
            r = _http.get(f"{backend_url}/health", timeout=attempt_timeout)
            if r.ok:
                _set_backend_error("")
                return True
        except requests.RequestException:
            time.sleep(1.0)
    return False


def detect_client_os() -> str:
    """Detect the visitor's OS ('windows' or 'macos') from browser headers or host platform."""
    try:
        hdrs = getattr(st, "context", None)
        ua = str((hdrs.headers if hdrs else {}).get("User-Agent") or "").lower()
        if "windows" in ua or "win64" in ua or "win32" in ua:
            return "windows"
        if "macintosh" in ua or "mac os x" in ua or "darwin" in ua:
            return "macos"
    except Exception:
        pass
    return "windows" if sys.platform == "win32" else "macos"


# ---------------------------------------------------------------------- Auth & Pairing Helpers
def extract_pair_request() -> dict[str, str] | None:
    pair_code = ""
    challenge = ""
    device_name = ""
    try:
        qp = st.query_params
        pair_code = str(qp.get("pair") or "").strip().upper().replace("-", "")
        challenge = str(qp.get("ch") or "").strip().lower()
        device_name = str(qp.get("device") or "").strip()
    except Exception:
        pass
    if not pair_code:
        try:
            ck = st.context.cookies
            pair_code = str(ck.get("la_pair_code") or "").strip().upper().replace("-", "")
            challenge = str(ck.get("la_pair_ch") or "").strip().lower()
            device_name = str(ck.get("la_pair_dev") or "").strip()
        except Exception:
            pass
    if not pair_code:
        return None
    return {
        "pair_code": pair_code,
        "claim_challenge": challenge,
        "device_name": device_name or "LifeAnalytics Device",
    }


def persist_pair_request_in_browser(pair_req: dict[str, str]) -> None:
    payload_json = json.dumps(
        {
            "pair": pair_req["pair_code"],
            "ch": pair_req.get("claim_challenge", ""),
            "device": pair_req.get("device_name", "LifeAnalytics Device"),
            "ts": int(time.time()),
        },
        ensure_ascii=False,
    )
    code_js = json.dumps(pair_req["pair_code"])
    ch_js = json.dumps(pair_req.get("claim_challenge", ""))
    dev_js = json.dumps(pair_req.get("device_name", "LifeAnalytics Device"))
    components.html(
        f"""
        <script>
        (function() {{
          try {{
            var sec = window.location.protocol === "https:" ? "; Secure" : "";
            var opts = "; path=/; max-age=600; SameSite=Lax" + sec;
            document.cookie = "la_pair_code=" + encodeURIComponent({code_js}) + opts;
            document.cookie = "la_pair_ch=" + encodeURIComponent({ch_js}) + opts;
            document.cookie = "la_pair_dev=" + encodeURIComponent({dev_js}) + opts;
            var raw = {json.dumps(payload_json)};
            localStorage.setItem("la_pair_req", raw);
            if (window.parent && window.parent !== window && window.parent.localStorage) {{
              window.parent.localStorage.setItem("la_pair_req", raw);
            }}
          }} catch (e) {{}}
        }})();
        </script>
        """,
        height=0,
    )


def restore_pair_request_if_needed() -> None:
    components.html(
        """
        <script>
        (function() {
          try {
            var raw = localStorage.getItem("la_pair_req")
              || (window.parent && window.parent !== window && window.parent.localStorage ? window.parent.localStorage.getItem("la_pair_req") : "");
            if (!raw) return;
            var obj = JSON.parse(raw);
            if (!obj || !obj.pair || (obj.ts && (Date.now() / 1000 - obj.ts > 600))) {
              localStorage.removeItem("la_pair_req");
              return;
            }
            var guardKey = "la_pair_restored_" + obj.pair;
            if (sessionStorage.getItem(guardKey)) return;
            sessionStorage.setItem(guardKey, "1");
            var tgtWin = (window.parent && window.parent !== window) ? window.parent : window;
            var u = new URL(tgtWin.location.href);
            if (!u.searchParams.get("pair")) {
              u.searchParams.set("pair", obj.pair);
              if (obj.ch) u.searchParams.set("ch", obj.ch);
              if (obj.device) u.searchParams.set("device", obj.device);
              localStorage.removeItem("la_pair_req");
              try { tgtWin.localStorage.removeItem("la_pair_req"); } catch (_) {}
              tgtWin.location.replace(u.toString());
            }
          } catch (e) {}
        })();
        </script>
        """,
        height=0,
    )


def clear_browser_pair_storage() -> None:
    components.html(
        """
        <script>
        (function() {
          try {
            var exp = "; path=/; max-age=0; SameSite=Lax";
            document.cookie = "la_pair_code=" + exp;
            document.cookie = "la_pair_ch=" + exp;
            document.cookie = "la_pair_dev=" + exp;
            localStorage.removeItem("la_pair_req");
            if (window.parent && window.parent !== window && window.parent.localStorage) {
              window.parent.localStorage.removeItem("la_pair_req");
            }
          } catch (e) {}
        })();
        </script>
        """,
        height=0,
    )


def format_pair_code_pretty(code: str) -> str:
    clean = code.strip().upper().replace("-", "")
    if len(clean) == 8:
        return f"{clean[:4]}-{clean[4:]}"
    return clean


def _sync_http_api_key(api_key: str, *, bearer_token: str = "") -> None:
    clean_bearer = bearer_token.strip()
    clean_admin = api_key.strip()
    if clean_bearer:
        _http.headers["Authorization"] = f"Bearer {clean_bearer}"
        _http.headers.pop("X-API-Key", None)
    else:
        _http.headers.pop("Authorization", None)
        if clean_admin:
            _http.headers["X-API-Key"] = clean_admin
        else:
            _http.headers.pop("X-API-Key", None)


def get_google_oidc_provider() -> str | None:
    try:
        auth_cfg = st.secrets.get("auth")
        if not isinstance(auth_cfg, Mapping):
            return None
        if not auth_cfg.get("redirect_uri") or not auth_cfg.get("cookie_secret"):
            return None
        google_cfg = auth_cfg.get("google")
        if isinstance(google_cfg, Mapping) and google_cfg.get("client_id"):
            return "google"
        if auth_cfg.get("client_id"):
            return "default"
    except Exception:
        pass
    return None


def is_google_logged_in() -> bool:
    try:
        return bool(getattr(st, "user", None) and getattr(st.user, "is_logged_in", False))
    except Exception:
        return False


def exchange_google_session(backend_url: str, admin_key: str) -> dict[str, Any] | None:
    try:
        u = st.user
        sub = str(u.get("sub") or u.get("email") or "").strip()
        email = str(u.get("email") or "").strip()
        name = str(u.get("name") or "").strip()
        picture = str(u.get("picture") or "").strip()
    except Exception:
        return None
    if not sub:
        return None

    cached = st.session_state.get("auth_session")
    if isinstance(cached, dict) and cached.get("google_sub") == sub and cached.get("session_token"):
        return cached

    headers: dict[str, str] = {}
    if admin_key.strip():
        headers["X-API-Key"] = admin_key.strip()
    try:
        resp = requests.post(
            f"{backend_url}/api/v1/auth/session",
            json={
                "provider": "google",
                "subject": sub,
                "email": email,
                "display_name": name,
                "avatar_url": picture,
                "timezone": DEFAULT_TIMEZONE,
            },
            headers=headers,
            timeout=15.0,
        )
        if resp.ok:
            data = resp.json()
            data["google_sub"] = sub
            st.session_state["auth_session"] = data
            st.session_state.pop("auth_error", None)
            return data
        st.session_state["auth_error"] = f"HTTP {resp.status_code}"
    except requests.RequestException:
        st.session_state["auth_error"] = "unreachable"
    return None


def verify_device_token_session(backend_url: str, raw_token: str) -> dict[str, Any] | None:
    clean = raw_token.strip()
    if not clean:
        return None
    try:
        resp = requests.get(
            f"{backend_url}/api/v1/auth/me",
            headers={"Authorization": f"Bearer {clean}"},
            timeout=10.0,
        )
        if resp.ok:
            data = resp.json()
            data["session_token"] = clean
            return data
    except requests.RequestException:
        pass
    return None


def resolve_active_auth(backend_url: str, admin_key: str) -> dict[str, Any] | None:
    if is_google_logged_in():
        sess = exchange_google_session(backend_url, admin_key)
        if sess is None and st.session_state.get("auth_error") == "unreachable" and _is_remote_backend(backend_url):
            if not st.session_state.get("auth_auto_woke"):
                st.session_state["auth_auto_woke"] = True
                with st.spinner("Đang khởi động không gian làm việc của bạn, vui lòng đợi vài giây..."):
                    if auto_wake_remote_backend(backend_url):
                        sess = exchange_google_session(backend_url, admin_key)
        return sess

    dev_tok = str(st.session_state.get("device_auth_token") or "").strip()
    if dev_tok:
        cached = st.session_state.get("device_auth_profile")
        if isinstance(cached, dict) and cached.get("session_token") == dev_tok:
            return cached
        profile = verify_device_token_session(backend_url, dev_tok)
        if profile is not None:
            st.session_state["device_auth_profile"] = profile
            return profile
        st.session_state.pop("device_auth_token", None)
        st.session_state.pop("device_auth_profile", None)

    is_local_host = not _is_remote_backend(backend_url)
    if st.session_state.get("local_dev_signed_in") or (is_local_host and not admin_key.strip() and not get_google_oidc_provider()):
        return {
            "user_id": "local_user",
            "display_name": "Không gian cục bộ",
            "email": "",
            "avatar_url": "",
            "session_token": "",
            "auth_kind": "local",
        }
    return None


def render_intro_video_showcase(
    *,
    badge: str = "So sánh trực quan",
    title: str = "Khác biệt khi bật Khiên Hyper Focus",
    description: str = (
        "Đặt cạnh hai ngày làm việc trên cùng một khung hình: một bên bật Khiên Hyper Focus "
        "chặn Facebook, YouTube, TikTok, Zalo để giữ nhịp 92 điểm; một bên liên tục đứt mạch "
        "với 24 tab mở và chỉ còn 38 điểm."
    ),
    side_by_side: bool = False,
    section_heading: str = "",
) -> bool:
    """Render the featured LifeAnalytics 30s comparison promo video card."""
    if not PROMO_VIDEO_PATH.is_file():
        return False

    copy_markup = (
        f'<div class="dw-video-copy">'
        f'<div><span class="dw-sanctuary-tag">{html.escape(badge)}</span></div>'
        f'<h3 class="dw-video-title">{html.escape(title)}</h3>'
        f'<p class="dw-video-desc">{html.escape(description)}</p>'
        f"</div>"
    )

    if section_heading:
        st.markdown(f'<h3 class="dw-section-heading">{html.escape(section_heading)}</h3>', unsafe_allow_html=True)

    with st.container(border=True):
        if side_by_side:
            vid_col, copy_col = st.columns([1.38, 1.0], gap="large")
            with vid_col:
                st.video(str(PROMO_VIDEO_PATH), format="video/mp4")
            with copy_col:
                render_html(copy_markup)
        else:
            st.video(str(PROMO_VIDEO_PATH), format="video/mp4")
            st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
            render_html(copy_markup)
    return True


def render_login_gate(backend_url: str, admin_key: str) -> None:
    provider = get_google_oidc_provider()
    is_local_host = not _is_remote_backend(backend_url)
    auth_err = str(st.session_state.get("auth_error") or "")
    pair_req = extract_pair_request()
    if pair_req is not None:
        persist_pair_request_in_browser(pair_req)

    render_html(
        """
        <div class="dw-topbar">
          <div class="dw-brand-cluster">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="12" r="9.5" stroke="#0E1E2E" stroke-width="1.8" />
              <circle cx="12" cy="12" r="3.5" fill="#1D63ED" />
            </svg>
            <h1 class="dw-title">LifeAnalytics</h1>
          </div>
          <div class="dw-meta-pills">
            <span class="dw-pill">Không gian làm việc sâu</span>
          </div>
        </div>
        """
    )

    client_os = detect_client_os()
    if PROMO_VIDEO_PATH.is_file():
        hero_col, center_col = st.columns([1.35, 1.0], gap="large")
        with hero_col:
            render_intro_video_showcase(side_by_side=False)
    else:
        _, center_col, _ = st.columns([1.0, 1.45, 1.0])
    with center_col:
        with st.container(border=True):
            st.markdown("### Đăng nhập để bắt đầu")
            st.caption("Dữ liệu tập trung, danh sách chặn và gợi ý AI được lưu riêng tư cho tài khoản của bạn.")

            if pair_req is not None:
                pretty_code = format_pair_code_pretty(pair_req["pair_code"])
                safe_dev = html.escape(pair_req["device_name"])
                st.success(
                    f"Đang chờ kết nối với **{safe_dev}** (mã `{pretty_code}`). "
                    "Đăng nhập ngay bên dưới — ứng dụng trên máy tính sẽ tự kích hoạt."
                )

            if is_google_logged_in() and auth_err:
                if auth_err == "unreachable":
                    st.warning("Không gian làm việc đang khởi động chậm. Vui lòng thử kết nối lại.")
                else:
                    st.error(f"Không thể khởi tạo phiên làm việc ({auth_err}). Hãy kiểm tra mã kết nối trong Cài đặt.")
                c_retry, c_out = st.columns(2)
                if c_retry.button("Kết nối lại", type="primary", use_container_width=True):
                    st.session_state.pop("auth_session", None)
                    st.session_state.pop("auth_auto_woke", None)
                    st.rerun()
                if c_out.button("Đăng xuất Google", use_container_width=True):
                    st.session_state.pop("auth_session", None)
                    st.logout()
                return

            if provider is not None:
                btn_label = "Đăng nhập Google & Kết nối thiết bị" if pair_req else "Đăng nhập bằng Google"
                if st.button(btn_label, type="primary", use_container_width=True):
                    st.login("google" if provider == "google" else None)
            else:
                if is_local_host and not admin_key.strip():
                    if st.button("Mở không gian làm việc ngay", type="primary", use_container_width=True):
                        st.session_state["local_dev_signed_in"] = True
                        st.rerun()
                else:
                    st.info("Chưa cấu hình đăng nhập Google. Bạn có thể đăng nhập bằng mã thiết bị bên dưới.")

            with st.expander("Đăng nhập bằng mã thiết bị cá nhân", expanded=False):
                tok_in = st.text_input("Dán mã thiết bị", value="", type="password", placeholder="la_dev_...").strip()
                if st.button("Vào bằng mã thiết bị", use_container_width=True) and tok_in:
                    prof = verify_device_token_session(backend_url, tok_in)
                    if prof is not None:
                        st.session_state["device_auth_token"] = tok_in
                        st.session_state["device_auth_profile"] = prof
                        st.rerun()
                    else:
                        st.error("Mã thiết bị không hợp lệ hoặc máy chủ chưa phản hồi.")

            with st.expander("Tải ứng dụng trên máy tính", expanded=False):
                primary_lbl = "Tải cho Windows 10/11 (.exe)" if client_os == "windows" else "Tải cho macOS (.app)"
                primary_url = WINDOWS_DOWNLOAD_URL if client_os == "windows" else MACOS_DOWNLOAD_URL
                alt_lbl = "Tải bản macOS (.app)" if client_os == "windows" else "Tải bản Windows 10/11 (.exe)"
                alt_url = MACOS_DOWNLOAD_URL if client_os == "windows" else WINDOWS_DOWNLOAD_URL
                st.link_button(primary_lbl, primary_url, use_container_width=True)
                st.link_button(alt_lbl, alt_url, use_container_width=True)


# ---------------------------------------------------------------------- Backend API Helpers
def fetch_live_status(
    backend_url: str,
    goal_hours: float,
    user_id: str = "local_user",
    timeout: float = 4.0,
) -> dict[str, Any] | None:
    try:
        resp = _http.get(
            f"{backend_url}/api/v1/live/status",
            params={"user_id": user_id, "goal_hours": goal_hours},
            timeout=timeout,
        )
        if resp.ok:
            _set_backend_error("")
            return resp.json()
        _set_backend_error("unauthorized" if resp.status_code == 401 else f"http_{resp.status_code}")
    except requests.Timeout:
        _set_backend_error("timeout")
    except requests.RequestException:
        _set_backend_error("unreachable")
    return None


def fetch_analytics_trends(
    backend_url: str,
    goal_hours: float,
    user_id: str = "local_user",
    days: int = 14,
    timeout: float = 4.0,
) -> dict[str, Any] | None:
    try:
        resp = _http.get(
            f"{backend_url}/api/v1/analytics/trends",
            params={"user_id": user_id, "goal_hours": goal_hours, "days": days},
            timeout=timeout,
        )
        if resp.ok:
            return resp.json()
    except requests.RequestException:
        pass
    return None


def trigger_focustime(
    backend_url: str,
    start: bool,
    minutes: int = 30,
    block_level: int = 1,
    user_id: str = "local_user",
) -> None:
    path = "/api/v1/focustime/start" if start else "/api/v1/focustime/stop"
    payload = (
        {"user_id": user_id, "target_minutes": minutes, "block_level": block_level}
        if start
        else {"user_id": user_id}
    )
    try:
        resp = _http.post(f"{backend_url}{path}", json=payload, timeout=4.0)
        if resp.status_code == 401:
            st.error("Phiên đăng nhập hết hạn — vui lòng đăng nhập lại để điều khiển Hyper Focus.")
    except requests.RequestException:
        st.error("Không kết nối được máy chủ để cập nhật Hyper Focus.")


def add_blocklist_target(backend_url: str, user_id: str, target: str) -> bool:
    try:
        r = _http.post(
            f"{backend_url}/api/v1/focustime/blocklist",
            json={"user_id": user_id, "target_app_or_domain": target.strip()},
            timeout=4.0,
        )
        return r.ok
    except requests.RequestException:
        return False


def remove_blocklist_target(backend_url: str, user_id: str, target: str) -> bool:
    try:
        r = _http.post(
            f"{backend_url}/api/v1/focustime/blocklist/remove",
            json={"user_id": user_id, "target_app_or_domain": target.strip()},
            timeout=4.0,
        )
        return r.ok
    except requests.RequestException:
        return False


def set_rule_override_target(
    backend_url: str,
    user_id: str,
    pattern: str,
    productivity_level: int,
    category: str,
) -> bool:
    try:
        r = _http.post(
            f"{backend_url}/api/v1/rules/override",
            json={
                "user_id": user_id,
                "pattern": pattern.strip(),
                "productivity_level": int(productivity_level),
                "category": category,
            },
            timeout=4.0,
        )
        return r.ok
    except requests.RequestException:
        return False


def remove_rule_override_target(backend_url: str, user_id: str, pattern: str) -> bool:
    try:
        r = _http.post(
            f"{backend_url}/api/v1/rules/override/remove",
            json={"user_id": user_id, "pattern": pattern.strip()},
            timeout=4.0,
        )
        return r.ok
    except requests.RequestException:
        return False


def request_snooze_2min(backend_url: str, user_id: str, target: str, duration_sec: int = 120) -> bool:
    try:
        r = _http.post(
            f"{backend_url}/api/v1/focustime/snooze",
            json={"user_id": user_id, "target": target.strip(), "duration_sec": int(duration_sec)},
            timeout=4.0,
        )
        return r.ok
    except requests.RequestException:
        return False


def detect_desktop_os_platform(
    current_activity: Mapping[str, Any] | None = None,
    permissions: Mapping[str, Any] | None = None,
) -> str:
    """Resolve active desktop OS ('windows' or 'macos') from live heartbeat or permission telemetry."""
    cur = current_activity or {}
    perms = permissions or {}
    raw_os = str(perms.get("os_platform") or cur.get("os_platform") or "").strip().lower()
    raw_src = str(cur.get("source") or "").strip().lower()
    if raw_os.startswith("win") or raw_src == "windows_native_app":
        return "windows"
    if raw_os in {"macos", "darwin", "mac"} or raw_src == "macos_native_app":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return detect_client_os()


def build_desktop_permission_summary(
    current_activity: Mapping[str, Any] | None = None,
    permissions: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build OS-adaptive desktop permission card metadata for macOS (`LifeAnalytics.app`) or Windows (`LifeAnalytics.exe`)."""
    perms = permissions or {}
    os_plat = detect_desktop_os_platform(current_activity, perms)
    auto_val = str(perms.get("automation_status") or "unknown")

    if os_plat == "windows":
        uia_val = perms.get("uia_available")
        if uia_val is None:
            uia_val = perms.get("ax_trusted")
        uia_ok = (uia_val is True) or (auto_val in {"granted", "granted_or_idle", "uia_active", "ready"})
        uia_badge = (
            "Đã sẵn sàng (24 trình duyệt)"
            if uia_ok
            else ("Đang suy luận qua tiêu đề cửa sổ" if uia_val is False else "Đang kiểm tra")
        )
        wasapi_badge = "Hoạt động (WASAPI)"
        needs_attention = (uia_val is False) or (auto_val == "denied")
        return {
            "os_platform": "windows",
            "expander_title": f"Cấp quyền cho LifeAnalytics.exe (UI Automation: {uia_badge})",
            "bullets_markdown": (
                f"- **Đọc địa chỉ trình duyệt (`Windows UI Automation`):** {uia_badge}\n"
                f"- **Nhận diện âm thanh bài giảng (`WASAPI`):** {wasapi_badge}\n"
                "- Bấm nút để nhảy thẳng tới đúng trang có công tắc gạt (không cần tự tìm trong Settings)."
            ),
            "button_label": "Mở cài đặt quyền Windows",
            "toast_message": "Đã gửi lệnh mở thẳng trang cài đặt có công tắc trên Windows.",
            "needs_attention": needs_attention,
        }

    ax_val = perms.get("ax_trusted")
    ax_badge = "Đã cấp quyền" if ax_val is True else ("Cần bật" if ax_val is False else "Đang kiểm tra")
    auto_ok = auto_val in {"granted", "granted_or_idle"}
    auto_badge = (
        "Đã cấp quyền"
        if auto_ok
        else ("Đang tắt trong Cài đặt" if auto_val == "denied" else "Cần xác nhận Allow")
    )
    needs_attention = (ax_val is False) or (not auto_ok and auto_val != "unknown")
    return {
        "os_platform": "macos",
        "expander_title": f"Cần cấp quyền cho ứng dụng macOS (Cửa sổ: {ax_badge}, Trình duyệt: {auto_badge})",
        "bullets_markdown": (
            f"- **Đọc tiêu đề cửa sổ (`Accessibility`):** {ax_badge}\n"
            f"- **Đọc địa chỉ tab trình duyệt (`Automation`):** {auto_badge}\n"
            "- Bấm nút bên phải để hệ thống hiện hộp thoại cấp quyền tự động."
        ),
        "button_label": "Cấp quyền trên macOS",
        "toast_message": "Đã gửi yêu cầu tới LifeAnalytics.app. Chọn Allow hoặc bật công tắc trong System Settings.",
        "needs_attention": needs_attention,
    }


def trigger_desktop_permissions(
    backend_url: str,
    user_id: str = "local_user",
    os_platform: str = "auto",
    target_pane: str = "",
) -> bool:
    payload: dict[str, Any] = {
        "user_id": user_id,
        "os_platform": os_platform,
        "open_settings_immediately": True,
    }
    if target_pane.strip():
        payload["target_pane"] = target_pane.strip()
    try:
        resp = _http.post(
            f"{backend_url}/api/v1/desktop/request-permissions",
            json=payload,
            timeout=4.0,
        )
        if resp.ok:
            return True
        if resp.status_code not in {404, 405, 501}:
            return False
    except requests.RequestException:
        return False

    try:
        fallback_resp = _http.post(
            f"{backend_url}/api/v1/macos/request-permissions",
            json={"user_id": user_id, "open_settings_immediately": True},
            timeout=4.0,
        )
        return fallback_resp.ok
    except requests.RequestException:
        return False


def refresh_live_ai_nudge(
    backend_url: str,
    goal_hours: float,
    custom_openai_key: str = "",
    user_id: str = "local_user",
) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    if custom_openai_key.strip():
        headers["X-OpenAI-Api-Key"] = custom_openai_key.strip()
    try:
        resp = _http.post(
            f"{backend_url}/api/v1/ai/refresh-live-suggestion",
            json={"user_id": user_id, "goal_hours": goal_hours},
            headers=headers,
            timeout=8.0,
        )
        if resp.ok:
            return resp.json()
    except requests.RequestException:
        pass
    return None


def _resolve_safe_return_url(raw_url: str) -> str:
    candidate = (raw_url or "").strip()
    if not candidate or any(ch in candidate for ch in ("\r", "\n", "\x00")):
        return DEFAULT_SAFE_RETURN_URL
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return DEFAULT_SAFE_RETURN_URL

    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return DEFAULT_SAFE_RETURN_URL
    if "focustime_blocked=1" in (parsed.query or "").lower():
        return DEFAULT_SAFE_RETURN_URL

    host = parsed.hostname.lower().rstrip(".")
    bare_host = host[4:] if host.startswith("www.") else host
    for blocked in DEFAULT_BLOCKED_DOMAINS:
        bd = blocked.lower()
        if host == bd or host.endswith(f".{bd}") or bare_host == bd or bare_host.endswith(f".{bd}"):
            return DEFAULT_SAFE_RETURN_URL
    if (bare_host == "youtube.com" or bare_host.endswith(".youtube.com") or bare_host == "youtu.be") and "/shorts" in (parsed.path or "").lower():
        return DEFAULT_SAFE_RETURN_URL

    return candidate


def render_focustime_shield_banner_if_redirected(backend_url: str, goal_hours: float = 4.0) -> bool:
    """Render dedicated full-page Daylight Shield Gate when redirected via `?focustime_blocked=1`."""
    try:
        qp = st.query_params
        if str(qp.get("focustime_blocked", "")) != "1":
            return False

        raw_dom = str(qp.get("domain") or "").strip()
        sanitized_dom = sanitize_text(raw_dom).strip() if raw_dom else ""
        dom = html.escape(sanitized_dom or "trang gây xao nhãng")

        raw_return = str(qp.get("return_to") or qp.get("safe_url") or "").strip()
        safe_return_url = _resolve_safe_return_url(raw_return)
        escaped_return_url = html.escape(safe_return_url, quote=True)

        status = fetch_live_status(backend_url, goal_hours, timeout=1.0)
        ft = (status or {}).get("focustime") or {}
        today = (status or {}).get("today") or {}

        rem_sec = float(ft.get("remaining_sec") or 0)
        rem_tag = (
            f"Còn lại {fmt_clock_hms(rem_sec)[3:] if rem_sec < 3600 else fmt_clock_hms(rem_sec)}"
            if rem_sec > 0
            else "Phiên bảo vệ đang hoạt động"
        )
        blocked_cnt = max(1, int(ft.get("blocked_attempts") or 1))
        focus_done = fmt_duration(float(today.get("focus_work_sec") or 0.0))

        render_html(
            f"""
            <style>
              section[data-testid="stSidebar"] {{ display: none !important; }}
            </style>
            <div class="dw-sanctuary-wrap">
              <div class="dw-sanctuary-shield">
                <div class="dw-sanctuary-pills">
                  <span class="dw-sanctuary-tag">deep-work-time · Hyper Focus đang bật</span>
                  <span class="dw-sanctuary-tag mint">{rem_tag}</span>
                  <span class="dw-sanctuary-tag slate">Đã giữ nhịp {blocked_cnt} lần</span>
                </div>
                <h1 class="dw-sanctuary-title">Đã giữ nhịp làm việc sâu trước {dom}</h1>
                <p class="dw-sanctuary-body">
                  Mỗi lần chuyển sang trang giải trí khiến não bộ cần trung bình 23 phút để lấy lại độ sâu tập trung.
                  Tab gây xao nhãng vừa được chuyển hướng tự động để bảo vệ phiên làm việc hiện tại.
                </p>
                <p class="dw-sanctuary-body" style="margin-bottom:0;">
                  Tiến độ hôm nay: <strong>{focus_done} / {goal_hours:.1f}h</strong>.
                  Bấm <strong>Quay về</strong> để mở lại Google an toàn hoặc dùng <code>Cmd+Tab</code> / <code>Alt+Tab</code> để chuyển sang ứng dụng khác bình thường.
                </p>
                <div class="dw-sanctuary-actions">
                  <a class="dw-sanctuary-cta" href="{escaped_return_url}" target="_blank" rel="noopener noreferrer">Quay về</a>
                </div>
              </div>
            </div>
            """
        )
        _, dash_col, snooze_col = st.columns([1.0, 1.4, 1.4])
        if dash_col.button("Mở bảng điều khiển", key="dw_shield_open_dash", use_container_width=True):
            try:
                st.query_params.clear()
            except Exception:
                pass
            st.rerun()
        if snooze_col.button("Mở tạm 2 phút (chờ 5s)", key="dw_shield_snooze_2m", use_container_width=True):
            snooze_target = sanitized_dom or "facebook.com"
            with st.spinner("Đang xác nhận mở tạm 2 phút (vui lòng đợi 5 giây)..."):
                time.sleep(5.0)
            if request_snooze_2min(backend_url, "local_user", snooze_target, duration_sec=120):
                st.success(f"Đã mở tạm `{snooze_target}` trong 2 phút. Bạn có thể mở lại tab ngay bây giờ.")
            else:
                st.warning("Chưa kết nối được máy chủ — hãy mở tạm trực tiếp từ ứng dụng trên thanh menu.")
        return True
    except Exception:
        return False


def render_studio_masthead(daily_goal_hours: float, ft_block_level: int) -> None:
    now_loc = datetime.now(ZoneInfo(DEFAULT_TIMEZONE))
    date_str = f"{WEEKDAY_VI.get(now_loc.weekday(), 'Hôm nay')}, {now_loc.strftime('%d/%m')}"
    shield_mode = "Chặn mạng xã hội" if ft_block_level == 1 else "Chặn cả tin nhắn"
    render_html(
        f"""
        <div class="dw-topbar">
          <div class="dw-brand-cluster">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="12" cy="12" r="9.5" stroke="#0E1E2E" stroke-width="1.8" />
              <circle cx="12" cy="12" r="3.5" fill="#1D63ED" />
            </svg>
            <h1 class="dw-title">LifeAnalytics</h1>
            <span class="dw-date-sep" aria-hidden="true"></span>
            <span class="dw-date-lbl">{date_str}</span>
          </div>
          <div class="dw-meta-pills">
            <span class="dw-pill">Mục tiêu <strong>{daily_goal_hours:.1f}h</strong></span>
            <span class="dw-pill">Khiên <strong>{shield_mode}</strong></span>
          </div>
        </div>
        """
    )


# ---------------------------------------------------------------------- Tab 1: Hôm nay
def render_today_tab(
    backend_url: str,
    daily_goal_hours: float,
    active_user_id: str,
    active_token: str,
    user_custom_openai_key: str,
) -> None:
    # Unified Session & Hyper Focus Controller (Single entry point for focus sessions)
    with st.container(border=True):
        fc1, fc2, fc3, fc4 = st.columns([2.0, 1.05, 1.25, 1.1])
        task_title = fc1.text_input(
            "Đầu việc đang làm",
            value=st.session_state.get("dw_focus_task", ""),
            placeholder="Ví dụ: Ôn tập Giải thuật, Thiết kế API...",
            key="dw_focus_task_input",
        )
        st.session_state["dw_focus_task"] = task_title

        dur_choice = fc2.selectbox(
            "Thời lượng",
            options=[25, 30, 50, 90],
            format_func=lambda m: f"{m} phút",
            index=1,
            key="dw_focus_duration_sel",
        )
        lvl_choice = fc3.selectbox(
            "Phạm vi chặn",
            options=[1, 2],
            format_func=lambda v: "Chặn mạng xã hội" if v == 1 else "Chặn cả tin nhắn",
            index=int(st.session_state.get("dw_block_level", 1)) - 1,
            key="dw_focus_level_sel",
        )
        st.session_state["dw_block_level"] = int(lvl_choice)

        with fc4:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            if st.button("Bật Hyper Focus", type="primary", use_container_width=True, key="dw_top_start_ft"):
                trigger_focustime(
                    backend_url,
                    start=True,
                    minutes=int(dur_choice),
                    block_level=int(lvl_choice),
                    user_id=active_user_id,
                )
                st.rerun()

        show_browser_timer = st.toggle(
            "Mở đồng hồ đếm ngược trực tiếp trên trình duyệt",
            value=False,
            key="dw_show_focus_room",
        )
        if show_browser_timer:
            cat_opts = ["Coding", "Education", "Productivity", "Personal", "Other"]
            t_col1, t_col2 = st.columns([1.2, 2.8])
            room_cat = t_col1.selectbox(
                "Nhóm công việc",
                options=cat_opts,
                format_func=vi_category,
                index=1,
                key="dw_room_cat_sel",
            )
            with t_col2:
                if st.button("Lưu phiên thủ công vào phân tích", key="dw_room_save_manual"):
                    ev = normalize_web_focus_session(
                        {
                            "task_title": sanitize_text(task_title or "Phiên làm việc sâu"),
                            "category": room_cat,
                            "active_duration_sec": float(dur_choice) * 60.0,
                        }
                    )
                    st.session_state["web_events"] = clean_web_events(st.session_state["web_events"] + [ev])
                    st.success("Đã lưu phiên vào mục Phân tích.")
            components.html(
                build_focus_room_html(
                    task_title=task_title or "Phiên làm việc sâu",
                    category=room_cat,
                    target_minutes=int(dur_choice),
                    backend_url=backend_url,
                    api_key=active_token,
                    user_id=active_user_id,
                    block_level=int(lvl_choice),
                ),
                height=224,
            )

    @live_fragment(2)
    def _live_panel() -> None:
        status = fetch_live_status(backend_url, daily_goal_hours, user_id=active_user_id)
        if status is None:
            last_err = str(st.session_state.get("last_backend_error", ""))
            is_remote = _is_remote_backend(backend_url)

            if last_err == "unauthorized":
                render_html(
                    """
                    <div class="dw-calm-notice">
                      <h3>Phiên làm việc chưa được xác thực</h3>
                      <p>Hãy kiểm tra mã kết nối máy chủ trong phần Cài đặt ở thanh bên trái hoặc đăng nhập lại.</p>
                    </div>
                    """
                )
                return

            if is_remote and last_err in {"timeout", "unreachable"} and not st.session_state.get("auto_wake_tried"):
                st.session_state["auto_wake_tried"] = True
                with st.spinner("Đang khởi động không gian làm việc của bạn, vui lòng đợi vài giây..."):
                    woke = auto_wake_remote_backend(backend_url)
                if woke:
                    st.session_state.pop("auto_wake_tried", None)
                    st.rerun()

            if is_remote:
                render_html(
                    """
                    <div class="dw-calm-notice">
                      <h3>Không gian làm việc đang khởi động</h3>
                      <p>Máy chủ đám mây đang thức dậy sau thời gian nghỉ. Bấm thử lại sau vài giây để xem nhịp trực tiếp.</p>
                    </div>
                    """
                )
                if st.button("Thử kết nối lại", type="primary"):
                    st.session_state.pop("auto_wake_tried", None)
                    st.rerun()
            else:
                render_html(
                    """
                    <div class="dw-calm-notice">
                      <h3>Đang chờ tín hiệu từ ứng dụng trên máy tính</h3>
                      <p>
                        Hãy mở ứng dụng <strong>LifeAnalytics</strong> trên thanh menu macOS hoặc khay hệ thống Windows
                        và đảm bảo dịch vụ đồng bộ cục bộ đang chạy.
                      </p>
                    </div>
                    """
                )
            return

        st.session_state.pop("auto_wake_tried", None)
        cur = status["current_activity"]
        today = status["today"]
        ft = status["focustime"]
        perms = status.get("permissions") or {}
        nudge = status.get("live_ai_suggestion") or {}
        ai_quota = status.get("ai_quota") or {}
        if ai_quota:
            st.session_state["last_ai_quota"] = ai_quota

        goal_sec = max(1.0, daily_goal_hours * 3600.0)
        focus_sec = float(today["focus_work_sec"])
        prog_pct = min(100.0, (focus_sec / goal_sec) * 100.0)
        total_act_sec = float(today.get("total_active_sec") or 0.0)
        raw_pace = str(today.get("goal_pace_message", "On pace"))
        pace_detail = today.get("goal_pace_detail") or {}
        pace_msg = "Chưa có dữ liệu" if total_act_sec <= 0 else html.escape(vi_pace(raw_pace))
        blocks_html = build_16_blocks_html(focus_sec, daily_goal_hours)
        block_min = int(round((daily_goal_hours * 60.0) / 16.0))

        pulse_num = float(today["productivity_pulse"])
        pulse_val = f"{pulse_num:.0f} / 100"
        pulse_band = html.escape(vi_pulse_band(today["pulse_band"]))
        pulse_note_cls = (
            "dw-ledger-note neutral"
            if total_act_sec <= 0
            else (
                "dw-ledger-note"
                if pulse_num >= 60.0
                else ("dw-ledger-note neutral" if pulse_num >= 45.0 else "dw-ledger-note warn")
            )
        )
        pace_note_cls = (
            "dw-ledger-note neutral"
            if total_act_sec <= 0
            else ("dw-ledger-note warn" if "tight" in raw_pace.lower() else "dw-ledger-note")
        )
        focus_dur = fmt_duration(focus_sec)
        dist_shifts = f"{today.get('distraction_shifts_per_hour', 0.0):.1f}/h"
        avg_sess_val = float(today.get("avg_session_min") or 0.0)
        sess_done = (
            f"{today.get('focus_sessions_completed', 0)} phiên · TB {avg_sess_val:.0f}p"
            if avg_sess_val > 0
            else f"{today.get('focus_sessions_completed', 0)} phiên hoàn tất"
        )
        comm_shifts = f"{today.get('comm_shifts_per_hour', 0.0):.1f}/h"
        ctx_switches = f"{today['context_switches']} lần chuyển cửa sổ"
        dist_dur = fmt_duration(today["distracting_sec"])
        f_score = "Điểm tập trung --" if total_act_sec <= 0 else f"Điểm tập trung {today['focus_score']:.1f}"
        if total_act_sec > 0 and pace_detail.get("mode") in {"chronotype", "blended"}:
            chrono_lbl = html.escape(str(pace_detail.get("chronotype_label") or ""))
            pace_sub = f"{pace_msg} ({chrono_lbl})" if chrono_lbl else pace_msg
        else:
            pace_sub = pace_msg

        detected_os = detect_desktop_os_platform(cur, perms)
        default_desktop_app = "Màn hình chính Windows" if detected_os == "windows" else "Màn hình chính macOS"
        if cur["is_tracking"]:
            lvl = int(cur["productivity_level"])
            is_idle_now = bool(cur["is_idle"])
            _, pill_bg, pill_fg = (
                ("#64748B", "#EEF4FA", "#334155")
                if is_idle_now
                else LEVEL_ACCENT.get(lvl, ("#64748B", "#EEF4FA", "#334155"))
            )
            dot_cls = "dw-live-dot idle" if is_idle_now else "dw-live-dot"
            src_label = html.escape(vi_source(cur.get("source")))
            state_txt = (
                f"Đang nghỉ ({cur['idle_seconds']}s không thao tác)"
                if is_idle_now
                else f"Đang theo dõi từ {src_label}"
            )
            app_disp = html.escape(str(cur["app_name"] or default_desktop_app))
            raw_ctx = f"{cur['domain']} ({cur['title']})" if cur["domain"] else str(cur["title"] or "Đang làm việc")
            ctx_disp = html.escape(raw_ctx[:115])
            cat_vi = vi_category(cur.get("category"))
            badge_txt = "Đang nghỉ" if is_idle_now else html.escape(cat_vi)
            streak_hms = fmt_clock_hms(float(cur["streak_sec"]))
        else:
            dot_cls = "dw-live-dot idle"
            state_txt = "Đang chờ tín hiệu từ ứng dụng trên máy tính"
            app_disp = "Sẵn sàng bắt đầu chu kỳ làm việc sâu"
            ctx_disp = "Mở LifeAnalytics trên macOS hoặc Windows để tự động ghi nhận hoạt động của bạn."
            pill_bg, pill_fg = "#EEF4FA", "#334155"
            badge_txt = "Đang chờ"
            streak_hms = "00:00:00"

        render_html(
            f"""
            <div class="dw-sheet">
              <div class="dw-hero-body">
                <div class="dw-stream-head">
                  <div class="dw-live-status">
                    <span class="{dot_cls}"></span>
                    <span>{state_txt}</span>
                  </div>
                  <span class="dw-badge" style="background:{pill_bg};color:{pill_fg};">{badge_txt}</span>
                </div>
                <div class="dw-chrono-grid">
                  <div>
                    <div class="dw-streak">{streak_hms}</div>
                    <div class="dw-streak-sub">Chuỗi phiên hiện tại</div>
                  </div>
                  <div class="dw-chrono-sep" aria-hidden="true"></div>
                  <div>
                    <h2 class="dw-horizon-app">{app_disp}</h2>
                    <p class="dw-horizon-ctx">{ctx_disp}</p>
                  </div>
                </div>
                <div class="dw-blocks-strip">
                  <div class="dw-goal-head">
                    <span>16 nhịp {block_min} phút trong mục tiêu ngày</span>
                    <strong>{focus_dur} / {daily_goal_hours:.1f}h ({prog_pct:.0f}% - {pace_msg})</strong>
                  </div>
                  <div class="dw-block-grid">{blocks_html}</div>
                </div>
              </div>
              <div class="dw-ledger" role="region" aria-label="Chỉ số hiệu suất hôm nay">
                <div class="dw-ledger-cell">
                  <div class="dw-ledger-label">Chỉ số nhịp hiệu suất</div>
                  <div class="dw-ledger-value">{pulse_val}</div>
                  <div class="{pulse_note_cls}">{pulse_band}</div>
                </div>
                <div class="dw-ledger-cell">
                  <div class="dw-ledger-label">Giờ tập trung sâu</div>
                  <div class="dw-ledger-value">{focus_dur}</div>
                  <div class="{pace_note_cls}">{pace_sub}</div>
                </div>
                <div class="dw-ledger-cell">
                  <div class="dw-ledger-label">Rời mạch mỗi giờ</div>
                  <div class="dw-ledger-value">{dist_shifts}</div>
                  <div class="dw-ledger-note neutral">{sess_done}</div>
                </div>
                <div class="dw-ledger-cell">
                  <div class="dw-ledger-label">Chuyển sang trò chuyện</div>
                  <div class="dw-ledger-value">{comm_shifts}</div>
                  <div class="dw-ledger-note neutral">{ctx_switches}</div>
                </div>
                <div class="dw-ledger-cell">
                  <div class="dw-ledger-label">Thời gian xao nhãng</div>
                  <div class="dw-ledger-value">{dist_dur}</div>
                  <div class="dw-ledger-note neutral">{f_score}</div>
                </div>
              </div>
            </div>
            """
        )

        # Active Hyper Focus status strip + AI Note
        act_left, act_right = st.columns([2.3, 1.0])
        with act_left:
            if nudge:
                ai_prov = html.escape(vi_provider(nudge.get("provider")))
                ai_head = html.escape(sanitize_text(str(nudge.get("headline") or "Ghi chú nhịp làm việc hiện tại")))
                ai_body = html.escape(sanitize_text(str(nudge.get("suggestion") or "")))
                render_html(
                    f"""
                    <div class="dw-note">
                      <div class="dw-note-meta">{ai_prov}</div>
                      <h3 class="dw-note-title">{ai_head}</h3>
                      <p class="dw-note-body">{ai_body}</p>
                    </div>
                    """
                )
        with act_right:
            blocked_cnt = int(ft.get("blocked_attempts", 0))
            if ft["is_active"]:
                stop_lbl = (
                    f"Dừng Hyper Focus ({fmt_duration(ft['remaining_sec'])}"
                    + (f", giữ {blocked_cnt} lần)" if blocked_cnt > 0 else ")")
                )
                if st.button(stop_lbl, type="primary", use_container_width=True, key="dw_live_stop_ft"):
                    trigger_focustime(backend_url, start=False, user_id=active_user_id)
                    st.rerun()
            else:
                if st.button("Bật nhanh 25 phút", type="secondary", use_container_width=True, key="dw_live_quick_25"):
                    trigger_focustime(
                        backend_url,
                        start=True,
                        minutes=25,
                        block_level=int(st.session_state.get("dw_block_level", 1)),
                        user_id=active_user_id,
                    )
                    st.rerun()
            if st.button("Làm mới gợi ý", use_container_width=True, key="dw_live_refresh_nudge"):
                res_n = refresh_live_ai_nudge(
                    backend_url,
                    daily_goal_hours,
                    custom_openai_key=user_custom_openai_key,
                    user_id=active_user_id,
                )
                if res_n and res_n.get("quota_exceeded"):
                    st.toast("Đã hết lượt AI miễn phí hôm nay — đang dùng gợi ý thống kê.")
                st.rerun()

        # Show OS permission banner whenever attention is needed or Windows UIA is not yet verified
        perm_ui = build_desktop_permission_summary(cur, perms)
        show_perm_banner = bool(perm_ui["needs_attention"]) or (
            perm_ui["os_platform"] == "windows" and perms.get("uia_available") is not True
        )
        if show_perm_banner:
            with st.expander(perm_ui["expander_title"], expanded=bool(perm_ui["needs_attention"])):
                p_col1, p_col2 = st.columns([1.85, 1.15])
                with p_col1:
                    st.markdown(perm_ui["bullets_markdown"])
                with p_col2:
                    if st.button(perm_ui["button_label"], type="secondary", use_container_width=True, key="dw_req_perm_btn"):
                        if trigger_desktop_permissions(
                            backend_url,
                            user_id=active_user_id,
                            os_platform=str(perm_ui["os_platform"]),
                        ):
                            st.toast(perm_ui["toast_message"])
                        else:
                            st.error("Không gửi được yêu cầu tới ứng dụng trên máy tính.")
                    if perm_ui["os_platform"] == "windows":
                        if st.button("Hiện icon khay Taskbar", use_container_width=True, key="dw_req_taskbar_btn"):
                            if trigger_desktop_permissions(
                                backend_url,
                                user_id=active_user_id,
                                os_platform="windows",
                                target_pane="taskbar",
                            ):
                                st.toast("Đã mở thẳng trang Taskbar để bạn gạt hiện icon LifeAnalytics.")
                            else:
                                st.error("Không gửi được yêu cầu tới ứng dụng Windows.")
                        if st.button("Tự bật khi mở máy (Startup)", use_container_width=True, key="dw_req_startup_btn"):
                            if trigger_desktop_permissions(
                                backend_url,
                                user_id=active_user_id,
                                os_platform="windows",
                                target_pane="startupapps",
                            ):
                                st.toast("Đã mở thẳng trang Startup Apps trên Windows.")
                            else:
                                st.error("Không gửi được yêu cầu tới ứng dụng Windows.")

        render_html(build_24h_rhythm_and_spectrum_html(today))

        st.markdown('<h3 class="dw-section-heading">Nhật ký ứng dụng và trang web hôm nay</h3>', unsafe_allow_html=True)
        top_list = today["top_activities"]
        if top_list:
            top_df = pd.DataFrame(
                [
                    {
                        "Ứng dụng / Trang web": item["name"],
                        "Nguồn ứng dụng": item["app_name"],
                        "Danh mục": vi_category(item["category"]),
                        "Mức tập trung": LEVEL_LABELS_VI.get(int(item["productivity_level"]), item["level_label"]),
                        "Thời lượng": fmt_duration(item["duration_sec"]),
                        "Tỷ trọng (%)": item["share_pct"],
                    }
                    for item in top_list
                ]
            )
            st.dataframe(top_df, use_container_width=True, hide_index=True)

            # Inline 1-Click Action Bar for Today's Tracked Activities (No manual typing!)
            item_names = list(dict.fromkeys(str(item["name"]) for item in top_list if str(item["name"]).strip()))
            if item_names:
                with st.container(border=True):
                    qa_sel, qb1, qb2, qb3, qb4 = st.columns([2.2, 0.9, 0.9, 0.9, 1.2])
                    chosen_target = qa_sel.selectbox(
                        "Chỉnh nhanh mức điểm hoặc chặn mục vừa dùng",
                        options=item_names,
                        key="dw_inline_act_select",
                    )
                    if qb1.button("+2 Học tập", use_container_width=True, key="dw_inline_plus2"):
                        if set_rule_override_target(backend_url, active_user_id, chosen_target, 2, "Education"):
                            st.toast(f"Đã gán `{chosen_target}` là Học tập (+2)")
                            st.rerun()
                    if qb2.button("0 Trung tính", use_container_width=True, key="dw_inline_zero"):
                        if set_rule_override_target(backend_url, active_user_id, chosen_target, 0, "Neutral"):
                            st.toast(f"Đã gán `{chosen_target}` là Trung tính (0)")
                            st.rerun()
                    if qb3.button("-2 Xao nhãng", use_container_width=True, key="dw_inline_minus2"):
                        if set_rule_override_target(backend_url, active_user_id, chosen_target, -2, "Entertainment"):
                            st.toast(f"Đã gán `{chosen_target}` là Xao nhãng (-2)")
                            st.rerun()
                    if qb4.button("Khóa khi tập trung", type="secondary", use_container_width=True, key="dw_inline_block"):
                        if add_blocklist_target(backend_url, active_user_id, chosen_target):
                            st.toast(f"Đã thêm `{chosen_target}` vào danh sách khóa Hyper Focus")
                            st.rerun()
        else:
            st.caption("Chưa có hoạt động nào được ghi nhận trong hôm nay.")

    _live_panel()
    render_intro_video_showcase(
        section_heading="Video giới thiệu ứng dụng",
        side_by_side=True,
    )


# ---------------------------------------------------------------------- Tab 2: Phân tích & Cố vấn AI
def render_analytics_and_coach_tab(
    effective_api_key: str,
    openai_model: str,
    backend_url: str,
    daily_goal_hours: float,
    active_user_id: str,
    user_custom_openai_key: str,
    research_mode: bool = False,
) -> None:
    st.markdown(
        '<h2 class="dw-section-heading">Bản đồ nhiệt 7 ngày &amp; Nhận xét từ Trợ lý AI</h2>'
        '<p class="dw-section-lead">Theo dõi khung giờ tập trung hiệu quả nhất trong tuần và nhận gợi ý cải thiện thói quen học tập.</p>',
        unsafe_allow_html=True,
    )

    live_status = fetch_live_status(backend_url, daily_goal_hours, user_id=active_user_id)
    live_top = live_status["today"]["top_activities"] if live_status else []
    live_timeline = (live_status["today"].get("timeline_segments") or []) if live_status else []

    with st.expander("Đồng bộ thêm lịch học & hoạt động GitHub (.ics, .csv, GitHub)", expanded=False):
        col_gh, col_up = st.columns(2)
        with col_gh:
            gh_user = st.text_input("Tên tài khoản GitHub", placeholder="hungdata", key="dw_gh_user_in")
            if st.button("Nạp sự kiện GitHub", use_container_width=True, key="dw_gh_btn") and gh_user.strip():
                gh_evs = fetch_github_coding_events(gh_user.strip())
                if gh_evs:
                    st.session_state["web_events"] = clean_web_events(
                        st.session_state["web_events"] + gh_evs, tz_name=DEFAULT_TIMEZONE
                    )
                    st.success(f"Đã nạp {len(gh_evs)} sự kiện lập trình từ GitHub.")
                else:
                    st.info("Không tìm thấy sự kiện công khai mới.")

        with col_up:
            uploaded = st.file_uploader("Tải lên tệp lịch học (.ics / .csv)", type=["ics", "csv"], key="dw_cal_upload")
            if uploaded is not None:
                raw_txt = uploaded.getvalue().decode("utf-8", errors="ignore")
                parsed = (
                    parse_calendar_ics(raw_txt)
                    if uploaded.name.lower().endswith(".ics")
                    else parse_study_csv(raw_txt)
                )
                if parsed:
                    st.session_state["web_events"] = clean_web_events(
                        st.session_state["web_events"] + parsed, tz_name=DEFAULT_TIMEZONE
                    )
                    st.success(f"Đã nạp {len(parsed)} phiên học từ tệp `{uploaded.name}`.")
                else:
                    st.warning("Tệp `.csv` cần có cột `title`, `start_ts` và `duration_min`.")

    combined_sessions: list[dict[str, Any]] = list(st.session_state["web_events"])
    if live_timeline:
        for seg in live_timeline:
            combined_sessions.append(
                {
                    "app_name": seg.get("app_name", "Web"),
                    "title": seg.get("label", "Hoạt động"),
                    "category": seg.get("category", "Other"),
                    "productivity_level": int(seg.get("productivity_level", 0)),
                    "duration_sec": float(seg.get("duration_sec", 0.0)),
                    "start_ts": seg.get("start_iso", datetime.now(timezone.utc).isoformat()),
                    "end_ts": seg.get("end_iso", datetime.now(timezone.utc).isoformat()),
                    "tab_switches": 0,
                }
            )
    else:
        for item in live_top:
            combined_sessions.append(
                {
                    "app_name": item["app_name"],
                    "title": item["name"],
                    "category": item["category"],
                    "productivity_level": item["productivity_level"],
                    "duration_sec": item["duration_sec"],
                    "start_ts": datetime.now(timezone.utc).isoformat(),
                    "tab_switches": 0,
                }
            )

    if combined_sessions:
        heatmap_sessions: list[dict[str, Any]] = list(st.session_state["web_events"])
        hourly_buckets = live_status["today"].get("hourly_buckets", []) if live_status else []
        local_tz = ZoneInfo(DEFAULT_TIMEZONE)
        today_local = datetime.now(local_tz).date()
        added_hourly = False
        for hb in hourly_buckets:
            f_min = float(hb.get("focus_min") or 0.0)
            if f_min > 0:
                hr = max(0, min(23, int(hb.get("hour", 0))))
                slot_dt = datetime(today_local.year, today_local.month, today_local.day, hr, 0, tzinfo=local_tz)
                heatmap_sessions.append(
                    {
                        "title": "Live Focus",
                        "category": "Coding",
                        "duration_sec": f_min * 60.0,
                        "start_ts": slot_dt.isoformat(),
                        "tab_switches": 0,
                    }
                )
                added_hourly = True
        if not added_hourly:
            heatmap_sessions = combined_sessions

        pulse_res = calculate_productivity_pulse(combined_sessions)
        summary = summarize_web_behavior(heatmap_sessions, tz_name=DEFAULT_TIMEZONE)
        real_avg_sess_min = compute_real_avg_session_min(combined_sessions)["avg_session_min"]
        if not st.session_state["web_events"] and live_status and live_status["today"].get("avg_session_min") is not None:
            real_avg_sess_min = float(live_status["today"]["avg_session_min"])
        score_res = calculate_focus_score(
            study_hours=pulse_res["focus_work_sec"] / 3600.0,
            study_goal_hours=daily_goal_hours,
            avg_session_min=real_avg_sess_min,
            social_media_hours=pulse_res["distracting_sec"] / 3600.0,
            tab_switches=int(live_status["today"].get("context_switches", 0)) if live_status else summary["tab_switches"],
        )

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Điểm tập trung", f"{score_res.total_score:.1f} / 100", score_res.band_label)
        m2.metric("Tổng giờ hiệu quả", f"{pulse_res['focus_work_sec'] / 3600.0:.1f}h")
        m3.metric("Độ dài phiên TB", f"{real_avg_sess_min:.0f} phút")
        m4.metric("Khung giờ vàng", summary["peak_window"])

        heatmap = build_7x24_study_heatmap(heatmap_sessions, tz_name=DEFAULT_TIMEZONE)
        daylight_scale = [
            [0.0, "#F4F8FC"],
            [0.25, "#DBEAFE"],
            [0.6, "#60A5FA"],
            [1.0, "#1D63ED"],
        ]
        fig_heat = go.Figure(
            go.Heatmap(
                z=heatmap,
                x=[f"{h:02d}h" for h in range(24)],
                y=["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "CN"],
                colorscale=daylight_scale,
                xgap=2,
                ygap=2,
                colorbar=dict(
                    title=dict(text="Phút", side="top"),
                    thickness=10,
                    len=0.86,
                    x=0.915,
                    xanchor="left",
                    xpad=2,
                ),
            )
        )
        style_daylight_figure(
            fig_heat,
            height=300,
            title_text="Mật độ tập trung sâu theo khung giờ (7 ngày × 24 giờ)",
            margin_right=24,
        )
        fig_heat.update_layout(
            xaxis=dict(domain=[0.0, 0.89]),
            yaxis=dict(autorange="reversed"),
        )
        st.plotly_chart(fig_heat, use_container_width=True)

        # Stage 5 Behavioral Visual Analytics: Context-Switch Sankey & Multi-Day Trends
        ctx_flow = extract_context_transitions(combined_sessions, tz_name=DEFAULT_TIMEZONE)
        transitions = (
            (live_status["today"].get("context_transitions") or [])
            if (live_status and not st.session_state["web_events"] and live_status["today"].get("context_transitions"))
            else ctx_flow["transitions"]
        )
        st.markdown(
            '<h3 class="dw-section-heading">Luồng chuyển dịch ngữ cảnh (Context-Switch Flow)</h3>',
            unsafe_allow_html=True,
        )
        if transitions:
            nodes_list: list[str] = []
            node_idx: dict[str, int] = {}
            for tr in transitions[:15]:
                src_node = f"Từ: {tr['source']}"
                tgt_node = f"Sang: {tr['target']}"
                for nm in (src_node, tgt_node):
                    if nm not in node_idx:
                        node_idx[nm] = len(nodes_list)
                        nodes_list.append(nm)
            link_colors = []
            for tr in transitions[:15]:
                ttype = tr.get("transition_type", "other")
                if ttype == "distraction_leak":
                    link_colors.append("rgba(217, 45, 75, 0.45)")
                elif ttype == "recovery":
                    link_colors.append("rgba(19, 138, 99, 0.40)")
                elif ttype == "productive_shift":
                    link_colors.append("rgba(29, 99, 237, 0.40)")
                else:
                    link_colors.append("rgba(148, 163, 184, 0.35)")
            fig_sankey = go.Figure(
                go.Sankey(
                    node=dict(
                        pad=14,
                        thickness=16,
                        line=dict(color="#E1EAF3", width=0.8),
                        label=nodes_list,
                        color=["#1D63ED" if n.startswith("Từ:") else "#334155" for n in nodes_list],
                    ),
                    link=dict(
                        source=[node_idx[f"Từ: {tr['source']}"] for tr in transitions[:15]],
                        target=[node_idx[f"Sang: {tr['target']}"] for tr in transitions[:15]],
                        value=[max(1, int(tr.get("count", 1))) for tr in transitions[:15]],
                        color=link_colors,
                    ),
                )
            )
            style_daylight_figure(
                fig_sankey,
                height=310,
                title_text="Dòng chuyển đổi từ tác vụ nguồn sang đích (đỏ: trượt sang xao nhãng)",
                margin_right=24,
            )
            st.plotly_chart(fig_sankey, use_container_width=True)

            tr_df = pd.DataFrame(
                [
                    {
                        "Tác vụ trước": tr["source"],
                        "Chuyển sang": tr["target"],
                        "Loại chuyển dịch": (
                            "Trượt sang xao nhãng"
                            if tr.get("transition_type") == "distraction_leak"
                            else (
                                "Quay lại tập trung"
                                if tr.get("transition_type") == "recovery"
                                else (
                                    "Chuyển việc hiệu quả"
                                    if tr.get("transition_type") == "productive_shift"
                                    else "Khác"
                                )
                            )
                        ),
                        "Số lần": int(tr.get("count", 0)),
                        "Thời lượng đích": fmt_duration(float(tr.get("target_duration_sec", 0.0))),
                    }
                    for tr in transitions[:10]
                ]
            )
            st.dataframe(tr_df, use_container_width=True, hide_index=True)
        else:
            st.caption("Chưa đủ chuỗi chuyển tiếp giữa các ứng dụng/tab để vẽ biểu đồ luồng.")

        trend_data = fetch_analytics_trends(
            backend_url,
            daily_goal_hours,
            user_id=active_user_id,
            days=14,
        ) or build_multiday_trend(
            combined_sessions,
            days=14,
            goal_hours=daily_goal_hours,
            tz_name=DEFAULT_TIMEZONE,
        )
        trend_summary = trend_data.get("summary") or {}
        daily_series = trend_data.get("daily_series") or []
        pace_detail_t = trend_data.get("goal_pace_detail") or {}

        st.markdown(
            '<h3 class="dw-section-heading">Xu hướng 14 ngày &amp; Nhịp độ Cá nhân (Chronotype)</h3>',
            unsafe_allow_html=True,
        )
        tc1, tc2, tc3, tc4 = st.columns(4)
        tc1.metric(
            "TB Tập trung 7 ngày",
            f"{float(trend_summary.get('mean_focus_hours_7d', 0.0)):.1f}h/ngày",
            f"{float(trend_summary.get('focus_hours_delta_7d', 0.0)):+.1f}h so với 7 ngày trước",
        )
        tc2.metric(
            "Focus Score TB 7 ngày",
            f"{float(trend_summary.get('mean_focus_score_7d', 0.0)):.1f} / 100",
        )
        tc3.metric(
            "Số ngày đạt mục tiêu",
            f"{int(trend_summary.get('goal_met_days', 0))} / {int(trend_summary.get('active_days', 0))} ngày",
        )
        tc4.metric(
            "Nhịp sinh học (Chronotype)",
            str(pace_detail_t.get("chronotype_label") or "Chưa đủ lịch sử"),
            (
                f"Đạt {float(pace_detail_t.get('actual_hours', 0.0)):.1f}h / kỳ vọng {float(pace_detail_t.get('expected_hours_by_now', 0.0)):.1f}h"
                if pace_detail_t
                else None
            ),
        )

        if daily_series:
            fig_trend = go.Figure()
            x_dates = [row["date"][5:] for row in daily_series]
            fig_trend.add_trace(
                go.Bar(
                    x=x_dates,
                    y=[row["focus_hours"] for row in daily_series],
                    name="Giờ tập trung",
                    marker_color="#1D63ED",
                )
            )
            fig_trend.add_trace(
                go.Bar(
                    x=x_dates,
                    y=[row["distracting_hours"] for row in daily_series],
                    name="Giờ xao nhãng",
                    marker_color="#D92D4B",
                )
            )
            fig_trend.add_trace(
                go.Scatter(
                    x=x_dates,
                    y=[row["focus_score"] for row in daily_series],
                    name="Focus Score",
                    yaxis="y2",
                    mode="lines+markers",
                    line=dict(color="#138A63", width=2.5),
                )
            )
            style_daylight_figure(
                fig_trend,
                height=300,
                title_text="Đối sánh Tập trung / Xao nhãng và Focus Score theo ngày",
                margin_right=48,
            )
            fig_trend.update_layout(
                barmode="group",
                yaxis=dict(title="Giờ"),
                yaxis2=dict(title="Focus Score", overlaying="y", side="right", range=[0, 105]),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
            st.plotly_chart(fig_trend, use_container_width=True)

        if st.session_state["web_events"]:
            with st.expander(f"Các phiên lịch học & GitHub đã đồng bộ ({len(st.session_state['web_events'])})"):
                ev_df = pd.DataFrame(
                    [
                        {
                            "Đầu việc / Sự kiện": sanitize_text(str(e.get("title") or "")),
                            "Nguồn": vi_source(e.get("source")),
                            "Danh mục": vi_category(e.get("category")),
                            "Thời lượng": fmt_duration(float(e.get("duration_sec") or 0.0)),
                        }
                        for e in st.session_state["web_events"]
                    ]
                )
                st.dataframe(ev_df, use_container_width=True, hide_index=True)

        ai_cta_col, ai_quota_col = st.columns([1.2, 1.8])
        with ai_cta_col:
            run_ai_btn = st.button("Tạo nhận xét cá nhân hóa từ AI", type="primary", use_container_width=True)
        with ai_quota_col:
            ai_quota_slot = st.empty()
            q_info = (live_status or {}).get("ai_quota") or st.session_state.get("last_ai_quota")
            render_insights_quota_caption(ai_quota_slot, q_info)
        if run_ai_btn:
            with st.spinner("Đang tổng hợp nhận xét cá nhân hóa..."):
                headers_ai: dict[str, str] = {}
                if user_custom_openai_key.strip():
                    headers_ai["X-OpenAI-Api-Key"] = user_custom_openai_key.strip()
                payload_ai = {
                    "user_id": active_user_id,
                    "study_hours": round(pulse_res["focus_work_sec"] / 3600.0, 2),
                    "study_goal_hours": daily_goal_hours,
                    "productivity_pulse": pulse_res["pulse_score"],
                    "avg_session_min": real_avg_sess_min,
                    "tab_switches": summary["tab_switches"],
                    "peak_window": summary["peak_window"],
                    "sessions": combined_sessions[:30],
                }
                api_ins = None
                try:
                    r_ai = _http.post(
                        f"{backend_url}/api/v1/ai/insights",
                        json=payload_ai,
                        headers=headers_ai,
                        timeout=20.0,
                    )
                    if r_ai.ok:
                        body_ai = r_ai.json()
                        api_ins = body_ai.get("insight")
                        if isinstance(body_ai.get("ai_quota"), dict) and body_ai["ai_quota"]:
                            st.session_state["last_ai_quota"] = body_ai["ai_quota"]
                            render_insights_quota_caption(ai_quota_slot, body_ai["ai_quota"])
                        if body_ai.get("quota_exceeded"):
                            st.info("Đã hết lượt Insights AI dùng chung hôm nay — đang hiển thị phân tích thống kê.")
                except requests.RequestException:
                    api_ins = None

                if api_ins is None:
                    api_ins = generate_non_causal_insights(
                        metrics_summary={
                            "study_hours": round(pulse_res["focus_work_sec"] / 3600.0, 2),
                            "study_goal_hours": daily_goal_hours,
                            "productivity_pulse": pulse_res["pulse_score"],
                            "tab_switches": summary["tab_switches"],
                            "peak_window": summary["peak_window"],
                        },
                        focus_breakdown=score_res.to_dict(),
                        sessions=combined_sessions,
                        api_key=user_custom_openai_key or (effective_api_key if not _is_remote_backend(backend_url) else ""),
                        model=openai_model,
                    )
                st.session_state["last_ai_insight"] = api_ins

        if st.session_state["last_ai_insight"]:
            ins = st.session_state["last_ai_insight"]
            prov_lbl = vi_provider(ins.get("provider"))
            st.caption(f"{prov_lbl} ({ins['model']})")
            with st.container(border=True):
                st.markdown(ins["insight_markdown"])
    else:
        render_html(
            """
            <div class="dw-calm-notice">
              <h3>Chưa có dữ liệu để vẽ bản đồ nhiệt</h3>
              <p>Hãy mở ứng dụng LifeAnalytics trên máy tính hoặc đồng bộ lịch học / GitHub ở hộp bên trên để bắt đầu.</p>
            </div>
            """
        )

    if research_mode:
        st.divider()
        st.markdown(
            '<h2 class="dw-section-heading">Mô phỏng công thức Focus Score (Chế độ Nghiên cứu)</h2>'
            '<p class="dw-section-lead">Khảo sát tác động của độ dài phiên liền mạch, số lần chuyển ngữ cảnh và trọng số 4 trụ cột.</p>',
            unsafe_allow_html=True,
        )
        s1, s2 = st.columns(2)
        with s1:
            sim_study = st.slider("Giờ làm việc sâu thực tế (giờ)", 0.0, 12.0, 4.5, 0.25)
            sim_goal = st.slider("Mục tiêu ngày (giờ)", 0.5, 12.0, 5.0, 0.5)
            sim_sess = st.slider("Độ dài phiên liền mạch trung bình (phút)", 5, 120, 45, 5)
            sim_switches = st.slider("Số lần rời mạch sang mạng xã hội", 0, 40, 4, 1)
        with s2:
            w1 = st.slider("Trọng số đạt mục tiêu thời lượng (%)", 0, 100, 35, 5)
            w2 = st.slider("Trọng số độ liền mạch Deep Work (%)", 0, 100, 30, 5)
            w3 = st.slider("Trọng số hạn chế xao nhãng (%)", 0, 100, 20, 5)
            w4 = st.slider("Trọng số hoàn thành đầu việc (%)", 0, 100, 15, 5)

        sim = calculate_focus_score(
            study_hours=sim_study,
            study_goal_hours=sim_goal,
            avg_session_min=float(sim_sess),
            social_media_hours=0.5,
            tab_switches=sim_switches,
            weights=(w1 / 100.0, w2 / 100.0, w3 / 100.0, w4 / 100.0),
        )
        band_txt = html.escape(str(sim.band_label))
        if sim.total_score >= 85.0:
            sim_bg, sim_fg = "#EDF4FF", "#1549B8"
        elif sim.total_score >= 70.0:
            sim_bg, sim_fg = "#E8F7F1", "#0B6B4C"
        elif sim.total_score >= 50.0:
            sim_bg, sim_fg = "#FEF3C7", "#92400E"
        else:
            sim_bg, sim_fg = "#FFF0F3", "#A61B38"

        render_html(
            f"""
            <div class="dw-sim-result">
              <div>
                <div style="font-size:12.5px;color:#5B6E82;font-weight:500;">Điểm Focus Score mô phỏng</div>
                <div style="font-size:28px;font-weight:600;color:#0E1E2E;font-variant-numeric:tabular-nums;letter-spacing:-0.02em;">
                  {sim.total_score:.1f} / 100
                </div>
              </div>
              <span class="dw-badge" style="background:{sim_bg};color:{sim_fg};font-size:13px;padding:6px 12px;">
                {band_txt}
              </span>
            </div>
            """
        )


# ---------------------------------------------------------------------- Tab 3: Thiết bị & Quy tắc chặn
def _render_removable_chips(
    items: list[str],
    key_prefix: str,
    on_remove: Callable[[str], None],
    cols_per_row: int = 4,
) -> None:
    if not items:
        return
    for row_start in range(0, len(items), cols_per_row):
        row_items = items[row_start : row_start + cols_per_row]
        cols = st.columns(cols_per_row)
        for col, item in zip(cols, row_items):
            short_lbl = item if len(item) <= 22 else (item[:20] + "…")
            if col.button(f"✕ {short_lbl}", key=f"{key_prefix}_{row_start}_{item}", use_container_width=True, help=f"Gỡ {item}"):
                on_remove(item)


def render_devices_and_rules_tab(
    backend_url: str,
    active_user_id: str,
    effective_api_key: str,
    user_custom_openai_key: str,
    dashboard_url: str = "https://deep-work-time.streamlit.app",
    research_mode: bool = False,
) -> None:
    clean_backend = (backend_url or DEFAULT_BACKEND_URL).rstrip("/")
    clean_dash = (dashboard_url or "https://deep-work-time.streamlit.app").rstrip("/")
    client_os = detect_client_os()

    # 1. Smart OS-Detected Download & 1-Click Device Pairing
    st.markdown('<h3 class="dw-section-heading">Ứng dụng trên máy tính &amp; Thiết bị đã kết nối</h3>', unsafe_allow_html=True)
    with st.container(border=True):
        primary_lbl = "Tải LifeAnalytics cho Windows 10/11 (.exe)" if client_os == "windows" else "Tải LifeAnalytics cho macOS (.app)"
        primary_url = WINDOWS_DOWNLOAD_URL if client_os == "windows" else MACOS_DOWNLOAD_URL
        alt_lbl = "Tải bản macOS (.app)" if client_os == "windows" else "Tải bản Windows 10/11 (.exe)"
        alt_url = MACOS_DOWNLOAD_URL if client_os == "windows" else WINDOWS_DOWNLOAD_URL

        d_main, d_alt = st.columns([1.6, 1.0])
        d_main.link_button(primary_lbl, primary_url, type="primary", use_container_width=True)
        with d_alt.expander("Hệ điều hành khác", expanded=False):
            st.link_button(alt_lbl, alt_url, use_container_width=True)
            st.link_button("Tiện ích trình duyệt (.zip)", EXTENSION_DOWNLOAD_URL, use_container_width=True)

        st.caption("Mở ứng dụng trên máy tính để tự động kết nối tài khoản Google, hoặc nhập mã 8 ký tự hiển thị trên ứng dụng:")
        mc1, mc2 = st.columns([2.0, 1.0])
        manual_pair = mc1.text_input("Mã kết nối trên ứng dụng", value="", placeholder="Ví dụ: K9M2-X4P8", key="dw_pair_code_in")
        if mc2.button("Kích hoạt thiết bị", use_container_width=True, key="dw_pair_code_btn") and manual_pair.strip():
            clean_code = manual_pair.strip().upper().replace("-", "")
            try:
                r_ap = _http.post(
                    f"{clean_backend}/api/v1/auth/pair-sessions/approve",
                    json={"user_id": active_user_id, "pair_code": clean_code},
                    timeout=10.0,
                )
                if r_ap.ok:
                    st.success(f"Đã kết nối thiết bị `{format_pair_code_pretty(clean_code)}`!")
                else:
                    detail = r_ap.json().get("detail", f"HTTP {r_ap.status_code}") if r_ap.headers.get("content-type", "").startswith("application/json") else f"HTTP {r_ap.status_code}"
                    st.error(f"Không kích hoạt được mã ({detail}).")
            except requests.RequestException:
                st.error("Chưa kết nối được tới máy chủ.")

        with st.expander("Quản lý thiết bị & Mã kết nối thủ công", expanded=False):
            dc1, dc2 = st.columns([2.1, 1.1])
            dev_name = dc1.text_input("Tên thiết bị mới", value="Máy tính cá nhân", key="dw_new_dev_name")
            if dc2.button("Tạo mã thiết bị", use_container_width=True, key="dw_new_dev_btn"):
                try:
                    r_tok = _http.post(
                        f"{clean_backend}/api/v1/auth/device-tokens",
                        json={"user_id": active_user_id, "device_name": dev_name.strip() or "LifeAnalytics Device"},
                        timeout=8.0,
                    )
                    if r_tok.ok:
                        st.session_state["newly_created_device_token"] = r_tok.json()
                    else:
                        st.error(f"Không tạo được mã thiết bị (HTTP {r_tok.status_code}).")
                except requests.RequestException:
                    st.error("Chưa kết nối được máy chủ.")

            new_tok = st.session_state.get("newly_created_device_token")
            if isinstance(new_tok, dict) and new_tok.get("token"):
                raw_t = str(new_tok["token"])
                st.success("Mã thiết bị mới (chỉ hiển thị 1 lần):")
                st.code(raw_t, language="text")
                pair_url = (
                    f"lifeanalytics://pair?token={quote(raw_t, safe='')}"
                    f"&backend={quote(clean_backend, safe='')}"
                    f"&dashboard={quote(clean_dash, safe='')}"
                )
                st.markdown(f"[Mở nhanh trong ứng dụng LifeAnalytics]({pair_url})")

            try:
                r_list = _http.get(
                    f"{clean_backend}/api/v1/auth/device-tokens",
                    params={"user_id": active_user_id},
                    timeout=4.0,
                )
                if r_list.ok:
                    toks = r_list.json().get("tokens", [])
                    if toks:
                        st.caption(f"Thiết bị đang hoạt động ({len(toks)}):")
                        for tk in toks:
                            tc1, tc2, tc3 = st.columns([1.8, 1.5, 0.8])
                            tc1.write(f"**{tk.get('device_name', 'Thiết bị')}**")
                            tc2.code(f"{tk.get('token_prefix', '')}...", language="text")
                            if tc3.button("Gỡ", key=f"rev_{tk['token_id']}", use_container_width=True):
                                _http.delete(
                                    f"{clean_backend}/api/v1/auth/device-tokens/{tk['token_id']}",
                                    params={"user_id": active_user_id},
                                    timeout=4.0,
                                )
                                st.rerun()
            except requests.RequestException:
                pass

    status = fetch_live_status(clean_backend, 4.0, user_id=active_user_id)
    cur_perm = (status or {}).get("current_activity") or {}
    perms_data = (status or {}).get("permissions") or {}
    dev_perm_ui = build_desktop_permission_summary(cur_perm, perms_data)
    with st.container(border=True):
        st.markdown(f"**{dev_perm_ui['expander_title']}**")
        pc1, pc2 = st.columns([1.85, 1.15])
        with pc1:
            st.markdown(dev_perm_ui["bullets_markdown"])
        with pc2:
            if st.button(
                dev_perm_ui["button_label"],
                type="secondary",
                use_container_width=True,
                key="dw_dev_req_perm_btn",
            ):
                if trigger_desktop_permissions(
                    clean_backend,
                    user_id=active_user_id,
                    os_platform=str(dev_perm_ui["os_platform"]),
                ):
                    st.toast(dev_perm_ui["toast_message"])
                else:
                    st.error("Không gửi được yêu cầu tới ứng dụng trên máy tính.")
            if dev_perm_ui["os_platform"] == "windows":
                if st.button("Hiện icon khay Taskbar", use_container_width=True, key="dw_dev_taskbar_btn"):
                    if trigger_desktop_permissions(
                        clean_backend,
                        user_id=active_user_id,
                        os_platform="windows",
                        target_pane="taskbar",
                    ):
                        st.toast("Đã mở thẳng trang Taskbar để bạn gạt hiện icon LifeAnalytics.")
                    else:
                        st.error("Không gửi được yêu cầu tới ứng dụng Windows.")
                if st.button("Tự bật khi mở máy (Startup)", use_container_width=True, key="dw_dev_startup_btn"):
                    if trigger_desktop_permissions(
                        clean_backend,
                        user_id=active_user_id,
                        os_platform="windows",
                        target_pane="startupapps",
                    ):
                        st.toast("Đã mở thẳng trang Startup Apps trên Windows.")
                    else:
                        st.error("Không gửi được yêu cầu tới ứng dụng Windows.")

    # 2. Visible & Removable Hyper Focus Blocklist Chips
    st.markdown('<h3 class="dw-section-heading">Danh sách chặn khi bật Hyper Focus</h3>', unsafe_allow_html=True)
    ft = (status or {}).get("focustime") or {}
    rules_map: dict[str, dict[str, Any]] = dict((status or {}).get("rule_overrides") or {})

    with st.container(border=True):
        bc1, bc2 = st.columns([2.5, 1.0])
        custom_blk = bc1.text_input(
            "Thêm trang web, ứng dụng hoặc link YouTube cần khóa",
            value="",
            placeholder="Ví dụ: vnexpress.net, Chess, hoặc link YouTube...",
            key="dw_add_block_input",
        )
        if bc2.button("Thêm vào danh sách khóa", type="primary", use_container_width=True, key="dw_add_block_btn") and custom_blk.strip():
            if add_blocklist_target(clean_backend, active_user_id, custom_blk.strip()):
                st.success(f"Đã thêm `{custom_blk.strip()}` vào danh sách khóa.")
                st.rerun()
            else:
                st.error("Không lưu được danh sách khóa.")

        custom_doms = list(ft.get("custom_blocked_domains") or [])
        custom_apps = list(ft.get("custom_blocked_apps") or [])
        all_doms = list(ft.get("blocked_domains") or [])
        all_apps = list(ft.get("blocked_apps") or [])
        snoozed = dict(ft.get("snoozed_targets") or {})

        if snoozed:
            snooze_str = ", ".join(f"{k} (còn {v}s)" for k, v in snoozed.items())
            st.info(f"Đang mở tạm 2 phút: {snooze_str}")

        custom_combined = list(dict.fromkeys(custom_doms + custom_apps))
        if custom_combined:
            st.caption("Mục bạn đã thêm (bấm ✕ để gỡ bỏ):")
            _render_removable_chips(
                custom_combined,
                key_prefix="dw_rm_custom",
                on_remove=lambda item: (remove_blocklist_target(clean_backend, active_user_id, item), st.rerun()),
            )

        default_doms = [d for d in all_doms if d not in custom_doms]
        default_apps = [a for a in all_apps if a not in custom_apps]
        with st.expander(f"Danh sách chặn mặc định ({len(default_doms)} trang web · {len(default_apps)} ứng dụng)", expanded=False):
            st.caption("Bấm ✕ vào bất kỳ mục nào bên dưới nếu bạn muốn cho phép mở trong Hyper Focus:")
            _render_removable_chips(
                default_doms + default_apps,
                key_prefix="dw_rm_def",
                on_remove=lambda item: (remove_blocklist_target(clean_backend, active_user_id, item), st.rerun()),
            )

        with st.expander("Kiểm tra nhanh một link YouTube (học tập hay giải trí)", expanded=False):
            yc1, yc2 = st.columns([2.5, 1.0])
            yt_test_url = yc1.text_input(
                "Dán đường link video YouTube",
                value="",
                placeholder="https://www.youtube.com/watch?v=...",
                key="dw_yt_ai_test_url",
            )
            if yc2.button("Kiểm tra video", use_container_width=True, key="dw_yt_ai_test_btn") and yt_test_url.strip():
                clean_yt_input = yt_test_url.strip()
                yt_headers: dict[str, str] = {}
                if user_custom_openai_key.strip():
                    yt_headers["X-OpenAI-API-Key"] = user_custom_openai_key.strip()
                yt_verdict: dict[str, Any] | None = None
                try:
                    r_yt = _http.post(
                        f"{clean_backend}/api/v1/ai/classify-youtube",
                        json={"user_id": active_user_id, "url": clean_yt_input, "prefer_ai": True},
                        headers=yt_headers,
                        timeout=8.0,
                    )
                    if r_yt.ok:
                        yt_verdict = r_yt.json()
                except requests.RequestException:
                    yt_verdict = None

                if yt_verdict is None:
                    local_coach = OpenAIStudyCoach(api_key=(user_custom_openai_key or effective_api_key).strip() or None)
                    yt_verdict = local_coach.classify_youtube_url(url=clean_yt_input, allow_oembed=True, prefer_ai=True)
                st.session_state["last_yt_ai_verdict"] = yt_verdict

            saved_yt = st.session_state.get("last_yt_ai_verdict")
            if isinstance(saved_yt, dict):
                will_block = bool(saved_yt.get("should_block_in_focustime"))
                v_lvl = int(saved_yt.get("productivity_level", 0))
                v_cat = vi_category(str(saved_yt.get("category", "Other")))
                v_title = str(saved_yt.get("video_title") or "").strip() or str(saved_yt.get("canonical_url") or "")
                v_reason = str(saved_yt.get("reason") or "").strip()
                v_url = str(saved_yt.get("canonical_url") or "").strip()
                v_vid = str(saved_yt.get("video_id") or "").strip()

                if will_block:
                    st.error(f"**Sẽ chặn khi bật Hyper Focus** · {v_cat}\n\n{v_title} — {v_reason}")
                else:
                    st.success(f"**Cho phép mở khi học tập** · {v_cat}\n\n{v_title} — {v_reason}")

                override_target = v_url or v_vid
                if override_target:
                    oc1, oc2 = st.columns(2)
                    if oc1.button("Đánh dấu là Video Học tập (+2)", use_container_width=True, key="dw_yt_pin_study"):
                        if set_rule_override_target(clean_backend, active_user_id, override_target, 2, "Education"):
                            st.success("Đã ghim là Video Học tập (+2).")
                            st.rerun()
                    if oc2.button("Khóa riêng video này (-2)", use_container_width=True, key="dw_yt_pin_block"):
                        if add_blocklist_target(clean_backend, active_user_id, override_target):
                            st.warning("Đã khóa riêng video này trong Hyper Focus.")
                            st.rerun()

    # 3. Visible & Removable Score Overrides
    st.markdown('<h3 class="dw-section-heading">Quy tắc phân loại tùy chỉnh (-2 đến +2)</h3>', unsafe_allow_html=True)
    with st.container(border=True):
        rc1, rc2, rc3, rc4 = st.columns([1.6, 1.2, 1.2, 0.9])
        pat_in = rc1.text_input("Ứng dụng hoặc trang web", value="", placeholder="reddit.com, Slack...", key="dw_rule_pat_in")
        lvl_in = rc2.selectbox(
            "Mức tập trung",
            options=[2, 1, 0, -1, -2],
            format_func=lambda v: LEVEL_LABELS_VI[v],
            index=1,
            key="dw_rule_lvl_in",
        )
        cat_in = rc3.selectbox(
            "Danh mục",
            options=list(VALID_CATEGORIES),
            format_func=vi_category,
            index=2,
            key="dw_rule_cat_in",
        )
        with rc4:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            if st.button("Lưu quy tắc", use_container_width=True, key="dw_rule_save_btn") and pat_in.strip():
                if set_rule_override_target(clean_backend, active_user_id, pat_in.strip(), int(lvl_in), cat_in):
                    st.success(f"Đã cập nhật `{pat_in.strip()}`.")
                    st.rerun()

        if rules_map:
            st.caption(f"Quy tắc bạn đã đặt ({len(rules_map)}):")
            for pat_k, rule_v in list(rules_map.items()):
                r1, r2, r3 = st.columns([2.2, 1.6, 0.7])
                r1.write(f"**{pat_k}**")
                r_lvl = int(rule_v.get("productivity_level", 0))
                r_cat = vi_category(rule_v.get("category", "Other"))
                r2.caption(f"{LEVEL_LABELS_VI.get(r_lvl, str(r_lvl))} · {r_cat}")
                if r3.button("✕ Gỡ", key=f"dw_rm_rule_{pat_k}", use_container_width=True):
                    remove_rule_override_target(clean_backend, active_user_id, pat_k)
                    st.rerun()
        else:
            st.caption("Chưa có quy tắc tùy chỉnh nào. Bạn có thể bấm chọn trực tiếp trong Nhật ký ở tab Hôm nay.")

    if research_mode:
        st.divider()
        st.markdown('<h3 class="dw-section-heading">Kiểm tra bộ lọc ẩn danh PII &amp; Token (Chế độ Nghiên cứu)</h3>', unsafe_allow_html=True)
        sample = st.text_input(
            "Nhập chuỗi cần kiểm tra ẩn danh:",
            value="https://github.com/login/oauth?access_token=gho_secret999 user@university.edu.vn",
            key="dw_pii_probe_in",
        )
        st.code(sanitize_text(sample), language="text", wrap_lines=True)


# ---------------------------------------------------------------------- Main Entrypoint
def main() -> None:
    st.set_page_config(
        page_title="LifeAnalytics",
        page_icon="◎",
        layout="wide",
    )
    inject_deepwork_studio_css()
    init_state()

    default_backend = resolve_config_value("BACKEND_URL", DEFAULT_BACKEND_URL).rstrip("/")
    server_life_key = resolve_config_value("LIFE_API_KEY", LIFE_API_KEY)
    dashboard_public_url = resolve_config_value("STREAMLIT_DASHBOARD_URL", "https://deep-work-time.streamlit.app").rstrip("/")
    _sync_http_api_key(server_life_key)

    if render_focustime_shield_banner_if_redirected(backend_url=default_backend):
        return

    server_key = resolve_server_openai_key()
    with st.sidebar:
        st.markdown(
            '<div style="font-size:16px;font-weight:600;color:#0E1E2E;letter-spacing:-0.01em;margin-bottom:4px;">Thiết lập</div>'
            '<div style="font-size:12.5px;color:#5B6E82;margin-bottom:16px;line-height:1.45;">Đặt mục tiêu tập trung mỗi ngày của bạn.</div>',
            unsafe_allow_html=True,
        )
        daily_goal_hours = st.slider("Mục tiêu tập trung sâu (giờ/ngày)", 1.0, 12.0, 4.0, 0.5)

        with st.expander("Cài đặt nâng cao & Khóa AI riêng", expanded=False):
            backend_url = st.text_input("Địa chỉ máy chủ", value=default_backend).rstrip("/")
            user_life_key = st.text_input("Mã kết nối dự phòng", value="", type="password").strip()
            user_key = st.text_input("Khóa OpenAI riêng (tuỳ chọn)", value="", type="password").strip()
            openai_model = st.selectbox("Mô hình AI", options=[DEFAULT_OPENAI_MODEL, "gpt-4o"], index=0)

    effective_admin_key = user_life_key or server_life_key
    active_auth = resolve_active_auth(backend_url, effective_admin_key)
    if active_auth is None:
        render_login_gate(backend_url, effective_admin_key)
        return

    active_user_id = str(active_auth.get("user_id") or "local_user")
    active_token = str(active_auth.get("session_token") or "")
    _sync_http_api_key(effective_admin_key, bearer_token=active_token)

    pair_req = extract_pair_request()
    if pair_req is None:
        restore_pair_request_if_needed()
    else:
        already_done = st.session_state.get("approved_pair_code") == pair_req["pair_code"]
        if not already_done:
            try:
                r_pair = _http.post(
                    f"{backend_url}/api/v1/auth/pair-sessions/approve",
                    json={
                        "user_id": active_user_id,
                        "pair_code": pair_req["pair_code"],
                        "claim_challenge": pair_req.get("claim_challenge", ""),
                        "device_name": pair_req.get("device_name", "LifeAnalytics Device"),
                    },
                    timeout=12.0,
                )
                if r_pair.ok:
                    pair_res = r_pair.json()
                    st.session_state["approved_pair_code"] = pair_req["pair_code"]
                    st.session_state["approved_pair_result"] = pair_res
                    clear_browser_pair_storage()
                    try:
                        for qp_k in ("pair", "ch", "device"):
                            st.query_params.pop(qp_k, None)
                    except Exception:
                        pass
                else:
                    st.warning("Chưa hoàn tất kết nối thiết bị. Bạn có thể thử bấm 'Mở lại' từ ứng dụng trên máy.")
            except requests.RequestException:
                st.warning("Đang khởi động máy chủ — tải lại trang sau vài giây để hoàn tất kết nối.")

    approved_info = st.session_state.get("approved_pair_result")
    if isinstance(approved_info, dict) and approved_info.get("pair_code"):
        dev_lbl = html.escape(str(approved_info.get("device_name") or "Thiết bị mới"))
        st.success(f"Đã kết nối thành công với **{dev_lbl}**! Ứng dụng sẽ bắt đầu ghi nhận ngay.")
        raw_pair_tok = str(approved_info.get("token") or "")
        if raw_pair_tok and "chrome" not in dev_lbl.lower():
            deep_pair = (
                f"lifeanalytics://pair?token={quote(raw_pair_tok, safe='')}"
                f"&backend={quote(backend_url, safe='')}"
                f"&dashboard={quote(dashboard_public_url, safe='')}"
            )
            bc1, bc2 = st.columns([1.6, 1.0])
            bc1.markdown(f"[Mở ngay ứng dụng LifeAnalytics]({deep_pair})")
            if bc2.button("Ẩn thông báo", use_container_width=True):
                st.session_state.pop("approved_pair_result", None)
                st.rerun()

    with st.sidebar:
        st.divider()
        disp_name = html.escape(str(active_auth.get("display_name") or active_user_id))
        disp_email = html.escape(str(active_auth.get("email") or ""))
        st.markdown(f"**Tài khoản:** {disp_name}")
        if disp_email:
            st.caption(disp_email)
        q_info = st.session_state.get("last_ai_quota") or active_auth.get("ai_quota")
        quota_rows = get_ai_quota_sidebar_rows(q_info)
        if quota_rows:
            rows_html = "".join(
                (
                    '<div style="display:flex;justify-content:space-between;align-items:baseline;'
                    'font-size:12px;line-height:1.55;color:var(--dw-muted);">'
                    f"<span>{html.escape(label)}</span>"
                    '<span style="font-variant-numeric:tabular-nums;color:var(--dw-ink);'
                    f'font-weight:600;">{rem}/{lim}</span>'
                    "</div>"
                )
                for label, rem, lim in quota_rows
            )
            render_html(
                '<div style="margin:4px 0 8px;padding:8px 10px;border:1px solid var(--dw-line);'
                'border-radius:8px;background:var(--dw-surface);">'
                '<div style="font-size:11px;font-weight:600;color:var(--dw-muted);margin-bottom:4px;">'
                "Lượt AI còn lại hôm nay</div>"
                f"{rows_html}</div>"
            )
        else:
            legacy_counts = _quota_bucket_counts(q_info, "live_nudge", default_limit=40, legacy_default_limit=40)
            if legacy_counts is not None:
                st.caption(f"Lượt AI hôm nay: còn {legacy_counts[0]}/{legacy_counts[1]}")
        if st.button("Đăng xuất", use_container_width=True):
            for k in (
                "auth_session",
                "device_auth_token",
                "device_auth_profile",
                "local_dev_signed_in",
                "newly_created_device_token",
                "approved_pair_code",
                "approved_pair_result",
            ):
                st.session_state.pop(k, None)
            if is_google_logged_in():
                st.logout()
            st.rerun()
        st.divider()
        research_mode = st.toggle("Chế độ Nghiên cứu / Demo", value=False, key="dw_research_mode_toggle")

    effective_key = user_key or server_key
    cur_lvl = int(st.session_state.get("dw_block_level", 1))
    render_studio_masthead(daily_goal_hours=daily_goal_hours, ft_block_level=cur_lvl)

    t1, t2, t3 = st.tabs(
        [
            "Hôm nay",
            "Phân tích & Cố vấn AI",
            "Thiết bị & Quy tắc chặn",
        ]
    )

    with t1:
        render_today_tab(
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
            active_user_id=active_user_id,
            active_token=active_token,
            user_custom_openai_key=user_key,
        )
    with t2:
        render_analytics_and_coach_tab(
            effective_api_key=effective_key,
            openai_model=openai_model,
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
            active_user_id=active_user_id,
            user_custom_openai_key=user_key,
            research_mode=research_mode,
        )
    with t3:
        render_devices_and_rules_tab(
            backend_url=backend_url,
            active_user_id=active_user_id,
            effective_api_key=effective_key,
            user_custom_openai_key=user_key,
            dashboard_url=dashboard_public_url,
            research_mode=research_mode,
        )


if __name__ == "__main__":
    main()
