"""
LifeAnalytics — Daylight Chronometer Deep Work Studio (`@st.fragment(run_every=2)`).

1. Real-Time 2s Live Tracking fed by Native macOS `LifeAnalytics.app` (`macos_app/`)
   and CLI `desktop_agent` (extension-free 22-browser + CoreAudio tracking).
2. Daylight Shield Gate when redirected via `?focustime_blocked=1&domain=...`.
3. 2-Level Hyper Focus Controller (`Level 1: -2 MXH` vs `Level 2: -2 MXH & -1 Chat/Comms`)
   + Daily Review shift metrics (`Distraction shifts/hr`, `Comm shifts/hr`, `Goal Pace`).
4. Official OpenAI `gpt-4o-mini` Context Advisor + 35/30/20/15 Simulator.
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

from backend.app.privacy import sanitize_text  # noqa: E402
from data_pipeline.cleaning.afk_cleaner import clean_web_events  # noqa: E402
from data_pipeline.collector.web_sources_client import (  # noqa: E402
    fetch_github_coding_events,
    normalize_web_focus_session,
    parse_calendar_ics,
    parse_study_csv,
)
from ml_engine.analytics.web_stats import (  # noqa: E402
    build_7x24_study_heatmap,
    summarize_web_behavior,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights  # noqa: E402
from ml_engine.openai_service import DEFAULT_BLOCKED_DOMAINS, VALID_CATEGORIES  # noqa: E402
from ml_engine.scoring.focus_score import (  # noqa: E402
    calculate_focus_score,
    calculate_productivity_pulse,
)
from web_workspace.focus_room import build_focus_room_html  # noqa: E402
from web_workspace.jitai import MIN_REASON_CHARS, nudge_message  # noqa: E402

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

# One pooled HTTP session that always carries the X-API-Key header when configured.
_http = requests.Session()
if LIFE_API_KEY:
    _http.headers["X-API-Key"] = LIFE_API_KEY
DEFAULT_TIMEZONE = resolve_config_value("TIMEZONE", "Asia/Ho_Chi_Minh")
DEFAULT_OPENAI_MODEL = resolve_config_value("OPENAI_MODEL", "gpt-4o-mini")
MACOS_DOWNLOAD_URL = resolve_config_value(
    "MACOS_DOWNLOAD_URL",
    "https://github.com/hungdata/LifeAnalytics/releases/latest/download/LifeAnalytics-macOS.zip",
)
EXTENSION_DOWNLOAD_URL = resolve_config_value(
    "EXTENSION_DOWNLOAD_URL",
    "https://github.com/hungdata/LifeAnalytics/releases/latest/download/LifeAnalytics-Chrome-Extension.zip",
)


def extract_pair_request() -> dict[str, str] | None:
    """Read pending PKCE pairing info (`pair`, `ch`, `device`) from query params or fallback cookies."""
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
    """Persist pending pair params in cookie + localStorage so they survive `st.login('google')` redirect."""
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
    """After Google OAuth redirects to `/` cleanly, replay pending pair params from `localStorage` once."""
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
    """Return configured Streamlit OIDC provider name ('google' or 'default'), else None."""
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
    """Exchange Streamlit Google OIDC identity for a per-user scoped backend session token."""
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
    """Resolve current signed-in user session (`Google OIDC`, `Device Token`, or explicit local workspace)."""
    if is_google_logged_in():
        return exchange_google_session(backend_url, admin_key)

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

    is_local_host = ("127.0.0.1" in backend_url) or ("localhost" in backend_url)
    if st.session_state.get("local_dev_signed_in") or (is_local_host and not admin_key.strip() and not get_google_oidc_provider()):
        return {
            "user_id": "local_user",
            "display_name": "Local Workspace",
            "email": "",
            "avatar_url": "",
            "session_token": "",
            "auth_kind": "local",
        }
    return None


def render_login_gate(backend_url: str, admin_key: str) -> None:
    """Render Daylight Chronometer Sign-In Gate with Google OAuth, Auto-Pairing & Device Token login."""
    provider = get_google_oidc_provider()
    is_local_host = ("127.0.0.1" in backend_url) or ("localhost" in backend_url)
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
            <span class="dw-pill">Đa người dùng · <strong>Google &amp; Neon</strong></span>
          </div>
        </div>
        """
    )

    _, center_col, _ = st.columns([1.0, 1.5, 1.0])
    with center_col:
        with st.container(border=True):
            st.markdown("### Đăng nhập vào không gian tập trung của bạn")
            st.caption("Mỗi tài khoản có dữ liệu thời gian, Khiên Hyper Focus, Device Token và hạn mức OpenAI tách biệt hoàn toàn.")

            if pair_req is not None:
                pretty_code = format_pair_code_pretty(pair_req["pair_code"])
                safe_dev = html.escape(pair_req["device_name"])
                st.success(
                    f"Đang chờ kết nối tự động với **{safe_dev}** (mã `{pretty_code}`). "
                    "Hãy đăng nhập Google ngay bên dưới — ứng dụng sẽ tự chạy ngay sau bước này!"
                )

            if is_google_logged_in() and auth_err:
                if auth_err == "unreachable":
                    st.warning("Đã xác thực Google, đang chờ máy chủ Render thức dậy (~30–50 giây). Bấm thử lại ngay bên dưới.")
                else:
                    st.error(f"Không tạo được phiên người dùng trên Backend ({auth_err}). Kiểm tra `LIFE_API_KEY` giữa Streamlit và Render.")
                c_retry, c_out = st.columns(2)
                if c_retry.button("Kết nối lại Backend", type="primary", use_container_width=True):
                    st.session_state.pop("auth_session", None)
                    st.rerun()
                if c_out.button("Đăng xuất Google", use_container_width=True):
                    st.session_state.pop("auth_session", None)
                    st.logout()
                return

            if provider is not None:
                btn_label = "Đăng nhập Google & Kích hoạt thiết bị" if pair_req else "Đăng nhập bằng Google"
                if st.button(btn_label, type="primary", use_container_width=True):
                    st.login("google" if provider == "google" else None)
            else:
                st.info(
                    "Chưa cấu hình Google OAuth (`[auth.google]`) trong Streamlit Secrets. "
                    "Bạn có thể đăng nhập bằng **Device Token** bên dưới hoặc thêm cấu hình Google OIDC vào Secrets."
                )
                with st.expander("Hướng dẫn bật nút Đăng nhập Google trong Streamlit Secrets"):
                    st.code(
                        '[auth]\n'
                        'redirect_uri = "https://deep-work-time.streamlit.app/oauth2callback"\n'
                        'cookie_secret = "chuoi-ngau-nhien-32-ky-tu-tro-len"\n\n'
                        '[auth.google]\n'
                        'client_id = "GOOGLE_CLIENT_ID.apps.googleusercontent.com"\n'
                        'client_secret = "GOOGLE_CLIENT_SECRET"\n'
                        'server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"',
                        language="toml",
                    )
                if is_local_host and not admin_key.strip():
                    if st.button("Mở không gian cục bộ (local_user)", type="primary", use_container_width=True):
                        st.session_state["local_dev_signed_in"] = True
                        st.rerun()

            with st.expander("Hoặc đăng nhập bằng Device Token (la_dev_...)", expanded=False):
                tok_in = st.text_input("Dán Device Token cá nhân", value="", type="password", placeholder="la_dev_...").strip()
                if st.button("Vào bằng Device Token", use_container_width=True) and tok_in:
                    prof = verify_device_token_session(backend_url, tok_in)
                    if prof is not None:
                        st.session_state["device_auth_token"] = tok_in
                        st.session_state["device_auth_profile"] = prof
                        st.rerun()
                    else:
                        st.error("Device Token không hợp lệ, đã bị thu hồi hoặc máy chủ Render đang ngủ.")

            with st.expander("Tải ứng dụng cài trên máy (kiểu RescueTime)", expanded=(pair_req is None)):
                st.caption("Tải `LifeAnalytics.app` cho macOS hoặc Extension Chrome — mở lên là tự bật trang đăng nhập Google để đồng bộ ngay.")
                dl1, dl2 = st.columns(2)
                dl1.link_button("Tải cho macOS (.zip)", MACOS_DOWNLOAD_URL, use_container_width=True)
                dl2.link_button("Tải Extension Chrome (.zip)", EXTENSION_DOWNLOAD_URL, use_container_width=True)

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
    if s.startswith("openai"):
        return "Gợi ý trực tiếp từ OpenAI"
    return "Ghi chú nhịp làm việc"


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
            padding-top: 1.6rem !important;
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
            padding: 10px 14px !important;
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
            padding: 24px 28px 22px;
          }
          .dw-stream-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            flex-wrap: wrap;
            margin-bottom: 16px;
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
            font-size: 44px;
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
            font-size: 22px !important;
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
            margin-top: 20px;
            padding-top: 16px;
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
            padding: 15px 20px;
            border-left: 1px solid var(--dw-hairline);
          }
          .dw-ledger-cell:first-child {
            border-left: none;
            padding-left: 28px;
          }
          .dw-ledger-label {
            font-size: 12px;
            font-weight: 500;
            color: var(--dw-muted);
            margin-bottom: 4px;
          }
          .dw-ledger-value {
            font-size: 21px;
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
            max-width: 70ch;
          }
          .dw-analytics-sheet {
            background: var(--dw-surface);
            border: 1px solid var(--dw-line);
            border-radius: 14px;
            display: grid;
            grid-template-columns: 1.38fr 1fr;
            overflow: hidden;
            margin: 14px 0 18px;
          }
          .dw-panel-left {
            padding: 22px 26px;
          }
          .dw-panel-right {
            padding: 22px 26px;
            border-left: 1px solid var(--dw-line);
            background: var(--dw-well);
          }
          .dw-panel-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 10px;
            flex-wrap: wrap;
            margin-bottom: 16px;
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
            gap: 12px;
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
            font-size: 17px !important;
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
          a.dw-sanctuary-cta:focus-visible {
            outline: 2px solid var(--dw-cobalt);
            outline-offset: 2px;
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
            transition: background-color 0.15s ease;
          }
          a.dw-sanctuary-secondary:hover {
            background: var(--dw-stone);
          }
          a.dw-sanctuary-secondary:focus-visible {
            outline: 2px solid var(--dw-cobalt);
            outline-offset: 2px;
          }
          .dw-deploy-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
          }
          .dw-deploy-cell {
            padding: 22px 24px;
            border-left: 1px solid var(--dw-line);
          }
          .dw-deploy-cell:first-child {
            border-left: none;
          }
          .stApp [data-testid="stMarkdownContainer"] .dw-deploy-title,
          .dw-deploy-title {
            font-family: var(--dw-sans) !important;
            font-size: 14.5px !important;
            font-weight: 600 !important;
            color: var(--dw-ink) !important;
            margin: 0 0 8px !important;
            padding: 0 !important;
            line-height: 1.35 !important;
          }
          .dw-deploy-copy {
            font-size: 13px;
            color: var(--dw-muted);
            margin: 0 0 10px;
            line-height: 1.55;
          }
          .dw-deploy-cmd {
            background: var(--dw-well);
            border: 1px solid var(--dw-hairline);
            border-radius: 7px;
            padding: 8px 11px;
            font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
            font-size: 12px;
            color: var(--dw-ink);
            line-height: 1.5;
            overflow-x: auto;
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
            margin: 0 0 16px;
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
            .dw-analytics-sheet,
            .dw-deploy-grid {
              grid-template-columns: 1fr;
            }
            .dw-panel-right,
            .dw-deploy-cell {
              border-left: none;
              border-top: 1px solid var(--dw-line);
            }
            .dw-deploy-cell:first-child {
              border-top: none;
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
    """Apply clean Be Vietnam Pro typography and matte porcelain planes to Plotly figures."""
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
          <h3 class="dw-panel-title">Phân bổ 5 mức nhận thức</h3>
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
            st.error("Phiên đăng nhập hết hạn hoặc thiếu mã truy cập để điều khiển Khiên Hyper Focus.")
    except requests.RequestException:
        st.error("Không kết nối được máy chủ FastAPI để cập nhật Khiên Hyper Focus.")


def trigger_macos_permissions(backend_url: str, user_id: str = "local_user") -> bool:
    """Trigger `LifeAnalytics.app` to pop official macOS Accessibility & Automation dialogs."""
    try:
        resp = _http.post(
            f"{backend_url}/api/v1/macos/request-permissions",
            json={"user_id": user_id, "open_settings_immediately": True},
            timeout=4.0,
        )
        return resp.ok
    except requests.RequestException:
        return False


def refresh_live_ai_nudge(
    backend_url: str,
    goal_hours: float,
    custom_openai_key: str = "",
    user_id: str = "local_user",
) -> dict[str, Any] | None:
    """Force an immediate synchronous refresh of the live context note."""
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


DEFAULT_SAFE_RETURN_URL = "https://www.google.com"


def _resolve_safe_return_url(raw_url: str) -> str:
    """Validate optional return URL: allow only http(s) URLs outside blocked distraction domains."""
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


def render_jitai_soft_gate(backend_url: str, domain: str, ft: Mapping[str, Any]) -> None:
    """JITAI soft block: thinking countdown first, then a reasoned 2-minute exception pass."""
    gate_key = f"jitai_gate_opened_{domain}"
    opened_at = st.session_state.setdefault(gate_key, time.time())
    countdown = int(ft.get("countdown_sec") or 0)
    st.markdown(
        f"**{nudge_message(domain, float(ft.get('remaining_sec') or 0), int(ft.get('block_episodes') or 0))}**"
    )

    if time.time() - opened_at < countdown:

        @st.fragment(run_every=1.0)
        def _countdown() -> None:
            left = countdown - int(time.time() - opened_at)
            if left <= 0:
                st.rerun()
            st.info(f"Hãy dành {left} giây để cân nhắc trước khi quyết định.")

        _countdown()
        return

    st.caption(f"Phiên này còn {int(ft.get('passes_left') or 0)} thẻ ngoại lệ, mỗi thẻ mở trang trong 2 phút.")
    reason = st.text_input(f"Lý do cần mở trang (ít nhất {MIN_REASON_CHARS} ký tự)", max_chars=200, key=f"jitai_reason_{domain}")
    if not st.button("Mở 2 phút", key=f"jitai_pass_{domain}"):
        return
    try:
        resp = _http.post(
            f"{backend_url}/api/v1/focustime/exception",
            json={"user_id": "local_user", "domain": domain, "reason": reason},
            timeout=4.0,
        )
        body = resp.json()
        detail = body.get("detail") if not resp.ok else ""
    except (requests.RequestException, ValueError):
        st.error("Không kết nối được máy chủ để cấp thẻ ngoại lệ.")
        return
    if not resp.ok:
        st.warning(str(detail or "Không cấp được thẻ ngoại lệ."))
        return
    st.session_state.pop(gate_key, None)
    left = int((body.get("focustime") or {}).get("passes_left") or 0)
    st.success(f"Đã cấp thẻ 2 phút. Sau thẻ này phiên còn {left} thẻ.")
    st.link_button(f"Mở {domain}", f"https://{quote(domain, safe='.-')}")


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
                  Bấm <strong>Quay về</strong> để mở lại Google an toàn hoặc dùng <code>Cmd+Tab</code> để chuyển sang ứng dụng khác bình thường.
                </p>
                <div class="dw-sanctuary-actions">
                  <a class="dw-sanctuary-cta" href="{escaped_return_url}" target="_blank" rel="noopener noreferrer">Quay về</a>
                </div>
              </div>
            </div>
            """
        )
        if sanitized_dom and ft.get("friction_tier") == "soft":
            render_jitai_soft_gate(backend_url, sanitized_dom.lower(), ft)
        _, dash_col, _ = st.columns([1.2, 1.4, 1.2])
        if dash_col.button("Mở bảng điều khiển", key="dw_shield_open_dash", use_container_width=True):
            try:
                st.query_params.clear()
            except Exception:
                pass
            st.rerun()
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


def render_rescuetime_live_tab(
    backend_url: str,
    daily_goal_hours: float,
    ft_block_level: int,
    effective_api_key: str = "",
    active_user_id: str = "local_user",
    user_custom_openai_key: str = "",
) -> None:
    @live_fragment(2)
    def _live_panel() -> None:
        status = fetch_live_status(backend_url, daily_goal_hours, user_id=active_user_id)
        if status is None:
            last_err = str(st.session_state.get("last_backend_error", ""))
            safe_url = html.escape(backend_url)
            is_local = ("127.0.0.1" in backend_url) or ("localhost" in backend_url)
            if last_err == "unauthorized":
                render_html(
                    f"""
                    <div class="dw-calm-notice">
                      <h3>Máy chủ từ chối kết nối (401 — Sai hoặc thiếu LIFE_API_KEY)</h3>
                      <p>
                        Backend tại <code>{safe_url}</code> yêu cầu mã <code>LIFE_API_KEY</code>.
                        Hãy dán đúng mã từ Render vào mục <strong>Secrets</strong> của Streamlit Cloud hoặc ô
                        <strong>Mã truy cập Backend</strong> ở thanh bên trái.
                      </p>
                    </div>
                    """
                )
            elif not is_local:
                render_html(
                    f"""
                    <div class="dw-calm-notice">
                      <h3>Đang chờ máy chủ backend tại {safe_url}</h3>
                      <p>
                        Nếu bạn đang dùng gói <strong>Render Free</strong>, máy chủ tự ngủ sau ~15 phút không có truy cập
                        và lần đánh thức đầu tiên mất khoảng <strong>30–50 giây</strong>.
                      </p>
                    </div>
                    """
                )
                if st.button("Đánh thức máy chủ Render ngay (chờ tối đa 55 giây)", use_container_width=False):
                    with st.spinner("Đang đánh thức máy chủ Render..."):
                        try:
                            r_health = _http.get(f"{backend_url}/health", timeout=55.0)
                            if r_health.ok:
                                st.success("Máy chủ đã thức dậy! Đang tải lại số liệu...")
                                st.rerun()
                            else:
                                st.warning(f"Máy chủ phản hồi mã HTTP {r_health.status_code}.")
                        except requests.RequestException as exc:
                            st.error(f"Chưa kết nối được tới {backend_url}: {exc}")
            else:
                render_html(
                    f"""
                    <div class="dw-calm-notice">
                      <h3>Chưa kết nối máy chủ nhịp tim ({safe_url})</h3>
                      <p>
                        Nếu chạy trên máy Mac, hãy bật dịch vụ FastAPI và mở <strong>LifeAnalytics.app</strong>.
                        Nếu đang xem bản web trên <strong>Streamlit Cloud</strong>, hãy cài biến <code>BACKEND_URL</code>
                        trong Secrets (hoặc thanh bên trái) trỏ tới địa chỉ Backend trên Render.
                      </p>
                    </div>
                    """
                )
                st.code(
                    "PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000\n"
                    "open macos_app/dist/LifeAnalytics.app",
                    language="bash",
                )
            return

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
        raw_pace = str(today.get("goal_pace_message", "On pace"))
        pace_msg = html.escape(vi_pace(raw_pace))
        blocks_html = build_16_blocks_html(focus_sec, daily_goal_hours)
        block_min = int(round((daily_goal_hours * 60.0) / 16.0))

        total_act_sec = float(today.get("total_active_sec") or 0.0)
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
        sess_done = f"{today.get('focus_sessions_completed', 0)} phiên hoàn tất"
        comm_shifts = f"{today.get('comm_shifts_per_hour', 0.0):.1f}/h"
        ctx_switches = f"{today['context_switches']} lần chuyển cửa sổ"
        dist_dur = fmt_duration(today["distracting_sec"])
        f_score = f"Điểm tập trung {today['focus_score']:.1f}"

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
                else f"Trực tiếp 2s từ {src_label}"
            )
            app_disp = html.escape(str(cur["app_name"] or "Màn hình chính macOS"))
            raw_ctx = f"{cur['domain']} ({cur['title']})" if cur["domain"] else str(cur["title"] or "Đang mở cửa sổ làm việc")
            ctx_disp = html.escape(raw_ctx[:115])
            cat_vi = vi_category(cur.get("category"))
            badge_txt = "Đang nghỉ" if is_idle_now else html.escape(cat_vi)
            streak_hms = fmt_clock_hms(float(cur["streak_sec"]))
        else:
            dot_cls = "dw-live-dot idle"
            state_txt = "Máy chủ sẵn sàng, đang chờ tín hiệu thiết bị"
            app_disp = "Sẵn sàng bắt đầu chu kỳ làm việc sâu"
            ctx_disp = "Mở LifeAnalytics trên thanh Menu Bar macOS hoặc bật tiện ích trình duyệt để tự động ghi nhận."
            pill_bg, pill_fg = "#EEF4FA", "#334155"
            badge_txt = "Chờ tín hiệu"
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
                  <div class="{pace_note_cls}">{pace_msg}</div>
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

        # Quiet Context Note & Single Primary Action Row
        act_left, act_right = st.columns([2.25, 1.0])
        with act_left:
            if nudge:
                ai_prov = html.escape(vi_provider(nudge.get("provider")))
                quota_suffix = ""
                if ai_quota:
                    q_rem = int(ai_quota.get("remaining", 0))
                    q_lim = int(ai_quota.get("daily_limit", 40))
                    quota_suffix = f" · Còn {q_rem}/{q_lim} lượt AI hôm nay"
                ai_head = html.escape(
                    sanitize_text(str(nudge.get("headline") or "Ghi chú nhịp làm việc hiện tại"))
                )
                ai_body = html.escape(sanitize_text(str(nudge.get("suggestion") or "")))
                render_html(
                    f"""
                    <div class="dw-note">
                      <div class="dw-note-meta">{ai_prov}{html.escape(quota_suffix)}</div>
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
                if st.button(stop_lbl, type="primary", use_container_width=True):
                    trigger_focustime(backend_url, start=False, user_id=active_user_id)
                    st.rerun()
            else:
                if st.button(
                    "Bật Hyper Focus 30 phút",
                    type="primary",
                    use_container_width=True,
                ):
                    trigger_focustime(backend_url, start=True, minutes=30, block_level=ft_block_level, user_id=active_user_id)
                    st.rerun()

            rec_act = str(nudge.get("recommended_action") or "keep_going")
            if rec_act == "start_focustime" and not ft["is_active"]:
                btn_c1, btn_c2 = st.columns(2)
                with btn_c1:
                    if st.button("Phiên 25 phút", use_container_width=True):
                        trigger_focustime(backend_url, start=True, minutes=25, block_level=ft_block_level, user_id=active_user_id)
                        st.rerun()
                with btn_c2:
                    if st.button("Làm mới gợi ý", use_container_width=True):
                        res_n = refresh_live_ai_nudge(
                            backend_url,
                            daily_goal_hours,
                            custom_openai_key=user_custom_openai_key,
                            user_id=active_user_id,
                        )
                        if res_n and res_n.get("quota_exceeded"):
                            st.toast("Đã hết lượt OpenAI miễn phí hôm nay — đang dùng gợi ý thống kê cục bộ.")
                        st.rerun()
            else:
                if st.button("Làm mới gợi ý", use_container_width=True):
                    res_n = refresh_live_ai_nudge(
                        backend_url,
                        daily_goal_hours,
                        custom_openai_key=user_custom_openai_key,
                        user_id=active_user_id,
                    )
                    if res_n and res_n.get("quota_exceeded"):
                        st.toast("Đã hết lượt OpenAI miễn phí hôm nay — đang dùng gợi ý thống kê cục bộ.")
                    st.rerun()

        # Architectural 24-Hour Daylight Rhythm & 5-Level Cognitive Spectrum (Zero-flicker HTML)
        render_html(build_24h_rhythm_and_spectrum_html(today))

        # macOS Permissions Bar (quietly collapsed when granted)
        ax_val = perms.get("ax_trusted")
        auto_val = str(perms.get("automation_status") or "unknown")
        ax_badge = "Đã cấp quyền" if ax_val is True else ("Cần bật" if ax_val is False else "Đang kiểm tra")
        auto_ok = auto_val in {"granted", "granted_or_idle"}
        auto_badge = (
            "Đã cấp quyền"
            if auto_ok
            else ("Đang tắt trong Cài đặt" if auto_val == "denied" else "Cần xác nhận Allow")
        )
        needs_perm_attention = (ax_val is False) or (not auto_ok and auto_val != "unknown")

        with st.expander(
            f"Quyền hệ thống macOS (Cửa sổ: {ax_badge}, Tab trình duyệt: {auto_badge})",
            expanded=needs_perm_attention,
        ):
            p_col1, p_col2 = st.columns([1.85, 1.15])
            with p_col1:
                st.markdown(
                    f"- **Đọc tiêu đề cửa sổ (`Accessibility`):** {ax_badge}\n"
                    f"- **Đọc địa chỉ tab trình duyệt (`Automation`):** {auto_badge}\n"
                    "- Khi chưa cấp quyền Automation, ứng dụng tự động suy luận ngữ cảnh qua tiêu đề cửa sổ `AXTitle`."
                )
            with p_col2:
                if st.button(
                    "Mở hộp thoại cấp quyền macOS",
                    type="secondary",
                    use_container_width=True,
                ):
                    if trigger_macos_permissions(backend_url, user_id=active_user_id):
                        st.toast(
                            "Đã gửi yêu cầu tới LifeAnalytics.app. Chọn Allow hoặc bật công tắc trong System Settings.",
                        )
                    else:
                        st.error("Không gửi được yêu cầu tới máy chủ Backend.")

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
        else:
            st.caption("Chưa có hoạt động nào được ghi nhận trong hôm nay.")

    _live_panel()

    with st.expander("Danh sách khóa Hyper Focus (Game macOS, mạng xã hội và mục tùy chỉnh)"):
        st.markdown(
            "- **Tự động nhận diện Game & Giải trí trên macOS (`LSApplicationCategoryType`):** Các ứng dụng thuộc nhóm `games`, `board-games`, `entertainment` (Chess, Steam, Roblox, Minecraft, Apple Arcade, TV) tự động được thu ẩn và bật màn hình bảo vệ dưới 0.6 giây.\n"
            "- **Trang web khóa mặc định:** `facebook.com`, `tiktok.com`, `instagram.com`, `threads.net`, `youtube.com/shorts`, `chess.com`, `lichess.org`, `netflix.com`."
        )
        bc1, bc2 = st.columns([2.4, 1.0])
        custom_blk = bc1.text_input(
            "Thêm ứng dụng hoặc tên miền cần khóa khi bật Hyper Focus (ví dụ: Chess, Music, vnexpress.net)",
            value="",
        )
        if bc2.button("Thêm vào danh sách khóa", use_container_width=True) and custom_blk.strip():
            try:
                rb = _http.post(
                    f"{backend_url}/api/v1/focustime/blocklist",
                    json={"user_id": active_user_id, "target_app_or_domain": custom_blk.strip()},
                    timeout=4.0,
                )
                if rb.ok:
                    st.success(f"Đã thêm `{custom_blk.strip()}` vào danh sách khóa Hyper Focus.")
                else:
                    st.error(f"Không lưu được danh sách khóa (HTTP {rb.status_code}).")
            except requests.RequestException:
                st.error("Máy chủ Backend hiện đang ngoại tuyến.")

    with st.expander("Tùy chỉnh mức điểm cho ứng dụng hoặc trang web (-2 đến +2)"):
        rc1, rc2, rc3, rc4 = st.columns([1.6, 1.2, 1.2, 0.9])
        pat_in = rc1.text_input("Tên ứng dụng hoặc tên miền (ví dụ: reddit.com, Slack, Preview)", value="")
        lvl_in = rc2.selectbox(
            "Mức đánh giá",
            options=[2, 1, 0, -1, -2],
            format_func=lambda v: LEVEL_LABELS_VI[v],
            index=1,
        )
        cat_in = rc3.selectbox(
            "Danh mục",
            options=list(VALID_CATEGORIES),
            format_func=vi_category,
            index=2,
        )
        if rc4.button("Lưu quy tắc", use_container_width=True) and pat_in.strip():
            try:
                r = _http.post(
                    f"{backend_url}/api/v1/rules/override",
                    json={
                        "user_id": active_user_id,
                        "pattern": pat_in.strip(),
                        "productivity_level": int(lvl_in),
                        "category": cat_in,
                    },
                    timeout=4.0,
                )
                if r.ok:
                    st.success(f"Đã cập nhật `{pat_in.strip()}` thành **{LEVEL_LABELS_VI[int(lvl_in)]}**.")
                else:
                    st.error(f"Không cập nhật được quy tắc (HTTP {r.status_code}).")
            except requests.RequestException:
                st.error("Máy chủ Backend hiện đang ngoại tuyến.")


def render_openai_coach_tab(
    effective_api_key: str,
    openai_model: str,
    backend_url: str,
    daily_goal_hours: float,
    active_user_id: str = "local_user",
    user_custom_openai_key: str = "",
) -> None:
    st.markdown(
        '<h2 class="dw-section-heading">Bản đồ nhiệt 7 ngày &amp; Phân tích từ OpenAI</h2>'
        '<p class="dw-section-lead">Kết hợp hoạt động trực tiếp với sự kiện GitHub công khai hoặc tệp lịch học (.ics, .csv) sau khi đã ẩn danh thông tin nhạy cảm.</p>',
        unsafe_allow_html=True,
    )

    live_status = fetch_live_status(backend_url, daily_goal_hours, user_id=active_user_id)
    live_top = live_status["today"]["top_activities"] if live_status else []

    col_gh, col_up = st.columns(2)
    with col_gh:
        gh_user = st.text_input("Đồng bộ sự kiện lập trình từ GitHub Username", placeholder="hungdata")
        if st.button("Nạp sự kiện GitHub", use_container_width=True) and gh_user.strip():
            gh_evs = fetch_github_coding_events(gh_user.strip())
            if gh_evs:
                st.session_state["web_events"] = clean_web_events(
                    st.session_state["web_events"] + gh_evs, tz_name=DEFAULT_TIMEZONE
                )
                st.success(f"Đã nạp {len(gh_evs)} sự kiện lập trình từ GitHub.")
            else:
                st.info("Không tìm thấy sự kiện Push hoặc Pull Request công khai mới.")

    with col_up:
        uploaded = st.file_uploader("Tải lên tệp lịch học (.ics / .csv)", type=["ics", "csv"])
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
                st.warning(
                    "Chưa đọc được phiên hợp lệ từ tệp tải lên. Với tệp `.csv`, cần có cột `title`, `start_ts` và `duration_min`."
                )

    combined_sessions: list[dict[str, Any]] = list(st.session_state["web_events"])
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

    if not combined_sessions:
        render_html(
            """
            <div class="dw-calm-notice">
              <h3>Chưa có dữ liệu phiên để lập bản đồ nhiệt</h3>
              <p>
                Mở <strong>LifeAnalytics.app</strong> để ghi nhận hoạt động thực tế, đồng bộ GitHub ở trên,
                hoặc lưu một phiên tại tab <strong>Phòng tập trung</strong>.
              </p>
            </div>
            """
        )
        return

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
    score_res = calculate_focus_score(
        study_hours=pulse_res["focus_work_sec"] / 3600.0,
        study_goal_hours=daily_goal_hours,
        avg_session_min=45.0,
        social_media_hours=pulse_res["distracting_sec"] / 3600.0,
        tab_switches=int(live_status["today"].get("context_switches", 0)) if live_status else summary["tab_switches"],
    )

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

    if st.session_state["web_events"]:
        with st.expander(f"Phiên học đã đồng bộ ({len(st.session_state['web_events'])} phiên)"):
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
        run_ai_btn = st.button("Tạo nhận xét cá nhân hóa từ OpenAI", type="primary", use_container_width=True)
    with ai_quota_col:
        q_info = (live_status or {}).get("ai_quota") or st.session_state.get("last_ai_quota")
        if isinstance(q_info, dict) and q_info:
            st.caption(
                f"Hạn mức AI hôm nay: còn **{q_info.get('remaining', 0)}/{q_info.get('daily_limit', 40)}** lượt "
                "(hoặc dùng khóa OpenAI riêng ở thanh bên để không giới hạn)."
            )
    if run_ai_btn:
        with st.spinner("Đang ẩn danh dữ liệu nhạy cảm và tổng hợp gợi ý..."):
            headers_ai: dict[str, str] = {}
            if user_custom_openai_key.strip():
                headers_ai["X-OpenAI-Api-Key"] = user_custom_openai_key.strip()
            payload_ai = {
                "user_id": active_user_id,
                "study_hours": round(pulse_res["focus_work_sec"] / 3600.0, 2),
                "study_goal_hours": daily_goal_hours,
                "productivity_pulse": pulse_res["pulse_score"],
                "avg_session_min": 45.0,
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
                    if body_ai.get("ai_quota"):
                        st.session_state["last_ai_quota"] = body_ai["ai_quota"]
                    if body_ai.get("quota_exceeded"):
                        st.info("Bạn đã dùng hết hạn mức OpenAI dùng chung hôm nay — đang hiển thị phân tích thống kê cục bộ.")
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
                    api_key=user_custom_openai_key or (effective_api_key if ("127.0.0.1" in backend_url or "localhost" in backend_url) else ""),
                    model=openai_model,
                )
            st.session_state["last_ai_insight"] = api_ins

    if st.session_state["last_ai_insight"]:
        ins = st.session_state["last_ai_insight"]
        prov_lbl = vi_provider(ins.get("provider"))
        st.caption(f"{prov_lbl} ({ins['model']})")
        with st.container(border=True):
            st.markdown(ins["insight_markdown"])


def render_focus_room_and_simulator_tab(
    backend_url: str, api_key: str = "", user_id: str = "local_user", block_level: int = 1
) -> None:
    st.markdown(
        '<h2 class="dw-section-heading">Phòng tập trung trực tuyến</h2>'
        '<p class="dw-section-lead">Đếm ngược phiên làm việc kết hợp W3C Page Visibility API để ghi nhận thời gian tập trung thực tế ngay trên trình duyệt.</p>',
        unsafe_allow_html=True,
    )
    c1, c2, c3 = st.columns([1.95, 1.05, 0.9])
    task_name = c1.text_input("Đầu việc cần hoàn thành", value="Giải thuật & Thiết kế Hệ thống")
    focus_cat = c2.selectbox(
        "Danh mục phiên",
        options=["Coding", "Education", "Productivity", "Personal", "Other"],
        format_func=vi_category,
        index=0,
    )
    target_m = c3.number_input("Thời lượng chu kỳ (phút)", min_value=5, max_value=180, value=25, step=5)
    soft_block = st.checkbox(
        "Chặn mềm thích ứng (JITAI): đếm ngược suy nghĩ và thẻ ngoại lệ 2 phút có lý do",
        value=False,
    )
    components.html(
        build_focus_room_html(
            task_title=task_name,
            category=focus_cat,
            target_minutes=int(target_m),
            backend_url=backend_url,
            api_key=api_key,
            user_id=user_id,
            block_level=block_level,
            intervention_mode="jitai" if soft_block else "hard",
        ),
        height=218,
    )
    if st.button("Lưu nhanh phiên hiện tại vào danh sách phân tích"):
        ev = normalize_web_focus_session(
            {
                "task_title": sanitize_text(task_name),
                "category": focus_cat,
                "active_duration_sec": float(target_m) * 60.0,
            }
        )
        st.session_state["web_events"] = clean_web_events(st.session_state["web_events"] + [ev])
        st.success("Đã lưu phiên tập trung vào bộ phân tích.")

    st.divider()
    st.markdown(
        '<h2 class="dw-section-heading">Mô phỏng công thức Focus Score (35% / 30% / 20% / 15%)</h2>'
        '<p class="dw-section-lead">Kiểm tra tác động của độ dài phiên liền mạch và số lần chuyển ngữ cảnh lên điểm tập trung tổng hợp.</p>',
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


def render_setup_and_deploy_tab(
    backend_url: str = "",
    active_user_id: str = "local_user",
    dashboard_url: str = "https://deep-work-time.streamlit.app",
) -> None:
    clean_backend = (backend_url or DEFAULT_BACKEND_URL).rstrip("/")
    clean_dash = (dashboard_url or "https://deep-work-time.streamlit.app").rstrip("/")
    safe_backend = html.escape(clean_backend)

    st.markdown('<h3 class="dw-section-heading">Tải ứng dụng &amp; Ghép nối nhanh</h3>', unsafe_allow_html=True)
    with st.container(border=True):
        c_dl1, c_dl2 = st.columns(2)
        c_dl1.link_button("Tải LifeAnalytics.app cho macOS (.zip)", MACOS_DOWNLOAD_URL, use_container_width=True)
        c_dl2.link_button("Tải Extension Chrome (.zip)", EXTENSION_DOWNLOAD_URL, use_container_width=True)
        st.caption("Sau khi cài `LifeAnalytics.app` hoặc Extension, bạn chỉ cần mở app để tự kết nối Google — hoặc nhập mã ghép nối 8 ký tự trên app tại đây:")
        mc1, mc2 = st.columns([2.0, 1.1])
        manual_pair = mc1.text_input("Mã ghép nối hiển thị trên app (vd: K9M2-X4P8)", value="", placeholder="XXXX-XXXX")
        if mc2.button("Kích hoạt mã ghép nối", use_container_width=True) and manual_pair.strip():
            clean_code = manual_pair.strip().upper().replace("-", "")
            try:
                r_ap = _http.post(
                    f"{clean_backend}/api/v1/auth/pair-sessions/approve",
                    json={"user_id": active_user_id, "pair_code": clean_code},
                    timeout=10.0,
                )
                if r_ap.ok:
                    st.success(f"Đã kích hoạt mã `{format_pair_code_pretty(clean_code)}`! App sẽ tự chạy trong 1–2 giây.")
                else:
                    detail = r_ap.json().get("detail", f"HTTP {r_ap.status_code}") if r_ap.headers.get("content-type", "").startswith("application/json") else f"HTTP {r_ap.status_code}"
                    st.error(f"Không kích hoạt được mã ({detail}).")
            except requests.RequestException:
                st.error("Không kết nối được tới máy chủ Backend.")

    st.markdown('<h3 class="dw-section-heading">Kết nối thiết bị &amp; Device Token cá nhân</h3>', unsafe_allow_html=True)
    st.markdown(
        '<p class="dw-section-lead">Mỗi người dùng tạo Device Token riêng (<code>la_dev_...</code>) để dán vào <strong>LifeAnalytics.app</strong> trên macOS hoặc tiện ích Chrome Extension mà không lộ mã quản trị hệ thống.</p>',
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        dc1, dc2 = st.columns([2.1, 1.1])
        dev_name = dc1.text_input("Tên thiết bị mới", value="MacBook / Chrome của tôi")
        if dc2.button("Tạo Device Token mới", type="primary", use_container_width=True):
            try:
                r_tok = _http.post(
                    f"{clean_backend}/api/v1/auth/device-tokens",
                    json={"user_id": active_user_id, "device_name": dev_name.strip() or "LifeAnalytics Device"},
                    timeout=8.0,
                )
                if r_tok.ok:
                    st.session_state["newly_created_device_token"] = r_tok.json()
                else:
                    st.error(f"Không tạo được Device Token (HTTP {r_tok.status_code}).")
            except requests.RequestException:
                st.error("Không kết nối được tới máy chủ Backend để tạo Device Token.")

        new_tok = st.session_state.get("newly_created_device_token")
        if isinstance(new_tok, dict) and new_tok.get("token"):
            raw_t = str(new_tok["token"])
            st.success("Đã tạo Device Token mới! Hãy sao chép ngay bên dưới (chỉ hiển thị 1 lần duy nhất):")
            st.code(raw_t, language="text")
            pair_url = (
                f"lifeanalytics://pair?token={quote(raw_t, safe='')}"
                f"&backend={quote(clean_backend, safe='')}"
                f"&dashboard={quote(clean_dash, safe='')}"
            )
            st.markdown(f"[Bấm để ghép nối tự động vào LifeAnalytics.app trên macOS]({pair_url})")
            st.code(
                f'defaults write io.hungdata.LifeAnalytics backendURL "{clean_backend}"\n'
                f'defaults write io.hungdata.LifeAnalytics apiKey "{raw_t}"\n'
                f'defaults write io.hungdata.LifeAnalytics dashboardURL "{clean_dash}"',
                language="bash",
            )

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
                        tc1.write(f"**{tk.get('device_name', 'Device')}**")
                        tc2.code(f"{tk.get('token_prefix', '')}...", language="text")
                        if tc3.button("Thu hồi", key=f"rev_{tk['token_id']}", use_container_width=True):
                            _http.delete(
                                f"{clean_backend}/api/v1/auth/device-tokens/{tk['token_id']}",
                                params={"user_id": active_user_id},
                                timeout=4.0,
                            )
                            st.rerun()
        except requests.RequestException:
            pass

    render_html(
        f"""
        <div class="dw-sheet">
          <div class="dw-deploy-grid">
            <div class="dw-deploy-cell">
              <h3 class="dw-deploy-title">Ứng dụng gốc trên Menu Bar macOS</h3>
              <p class="dw-deploy-copy">
                Biên dịch <strong>LifeAnalytics.app</strong> bằng Swift/SwiftUI gốc (<code>LSUIElement = true</code>),
                nhận diện 22 trình duyệt WebKit &amp; Chromium và ghép nối bằng Device Token riêng của bạn.
              </p>
              <div class="dw-deploy-cmd">defaults write io.hungdata.LifeAnalytics backendURL "{safe_backend}"<br/>defaults write io.hungdata.LifeAnalytics apiKey "la_dev_..."</div>
            </div>
            <div class="dw-deploy-cell">
              <h3 class="dw-deploy-title">Theo dõi 22 Trình Duyệt &amp; CoreAudio</h3>
              <p class="dw-deploy-copy">
                Không cần cài Chrome Extension! App gốc đọc URL qua AppleEvents (kèm fallback tiêu đề cửa sổ) và phát hiện âm thanh hệ thống qua <strong>CoreAudio</strong>.
              </p>
              <div class="dw-deploy-cmd">bash macos_app/build_app.sh &amp;&amp; open macos_app/dist/LifeAnalytics.app</div>
            </div>
            <div class="dw-deploy-cell">
              <h3 class="dw-deploy-title">Triển khai đa người dùng (Google + Neon)</h3>
              <p class="dw-deploy-copy">
                Mỗi tài khoản Google đăng nhập được cô lập dữ liệu trong <strong>Neon Postgres</strong> và có hạn mức lượt gọi OpenAI mỗi ngày riêng biệt.
              </p>
              <div class="dw-deploy-cmd">BACKEND_URL = "{safe_backend}"</div>
            </div>
          </div>
        </div>
        """
    )
    st.markdown('<h3 class="dw-section-heading">Kiểm tra bộ lọc ẩn danh PII &amp; Token</h3>', unsafe_allow_html=True)
    st.markdown(
        '<p class="dw-section-lead">Mọi địa chỉ email và khóa truy cập nhạy cảm trên URL đều được ẩn danh cục bộ trước khi lưu trữ hoặc gửi tới mô hình ngôn ngữ.</p>',
        unsafe_allow_html=True,
    )
    sample = st.text_input(
        "Nhập chuỗi cần kiểm tra ẩn danh:",
        value="https://github.com/login/oauth?access_token=gho_secret999 user@university.edu.vn",
    )
    st.code(sanitize_text(sample), language="text", wrap_lines=True)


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
            '<div style="font-size:16px;font-weight:600;color:#0E1E2E;letter-spacing:-0.01em;margin-bottom:4px;">Thiết lập phiên</div>'
            '<div style="font-size:12.5px;color:#5B6E82;margin-bottom:16px;line-height:1.45;">Điều chỉnh mục tiêu ngày và phạm vi bảo vệ của Khiên Hyper Focus.</div>',
            unsafe_allow_html=True,
        )
        daily_goal_hours = st.slider("Mục tiêu tập trung sâu mỗi ngày (giờ)", 1.0, 12.0, 4.0, 0.5)
        ft_block_level = st.radio(
            "Phạm vi Khiên Hyper Focus",
            options=[1, 2],
            format_func=lambda v: (
                "Chặn mạng xã hội & giải trí"
                if v == 1
                else "Chặn cả tin nhắn & trò chuyện"
            ),
            index=0,
        )

        with st.expander("Kết nối & khóa OpenAI cá nhân", expanded=False):
            backend_url = st.text_input("Địa chỉ máy chủ FastAPI", value=default_backend).rstrip("/")
            if server_life_key:
                st.caption("Đã nhận cấu hình kết nối máy chủ.")
            user_life_key = st.text_input("Mã kết nối dự phòng (tuỳ chọn)", value="", type="password").strip()
            if server_key:
                st.caption("Hệ thống đã có OpenAI mặc định (có giới hạn lượt/ngày).")
            user_key = st.text_input("Khóa OpenAI API riêng (không giới hạn lượt)", value="", type="password").strip()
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
                    st.warning(f"Chưa hoàn tất ghép nối thiết bị (HTTP {r_pair.status_code}). Bạn có thể bấm 'Mở lại' từ ứng dụng macOS.")
            except requests.RequestException:
                st.warning("Máy chủ Render đang khởi động — tải lại trang sau vài giây để hoàn tất ghép nối thiết bị.")

    approved_info = st.session_state.get("approved_pair_result")
    if isinstance(approved_info, dict) and approved_info.get("pair_code"):
        dev_lbl = html.escape(str(approved_info.get("device_name") or "Thiết bị mới"))
        st.success(
            f"Đã kết nối tự động với **{dev_lbl}**! Bạn có thể quay lại **LifeAnalytics.app** hoặc Chrome Extension — ứng dụng sẽ bắt đầu ghi nhận ngay."
        )
        raw_pair_tok = str(approved_info.get("token") or "")
        if raw_pair_tok and "chrome" not in dev_lbl.lower():
            deep_pair = (
                f"lifeanalytics://pair?token={quote(raw_pair_tok, safe='')}"
                f"&backend={quote(backend_url, safe='')}"
                f"&dashboard={quote(dashboard_public_url, safe='')}"
            )
            bc1, bc2 = st.columns([1.6, 1.0])
            bc1.markdown(f"[Mở ngay LifeAnalytics.app nếu app chưa tự chuyển màn hình]({deep_pair})")
            if bc2.button("Ẩn thông báo ghép nối", use_container_width=True):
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
        if isinstance(q_info, dict) and q_info:
            st.caption(f"OpenAI hôm nay: còn {q_info.get('remaining', 0)}/{q_info.get('daily_limit', 40)} lượt")
        if st.button("Đăng xuất", use_container_width=True):
            st.session_state.pop("auth_session", None)
            st.session_state.pop("device_auth_token", None)
            st.session_state.pop("device_auth_profile", None)
            st.session_state.pop("local_dev_signed_in", None)
            st.session_state.pop("newly_created_device_token", None)
            st.session_state.pop("approved_pair_code", None)
            st.session_state.pop("approved_pair_result", None)
            if is_google_logged_in():
                st.logout()
            st.rerun()

    effective_key = user_key or server_key
    render_studio_masthead(daily_goal_hours=daily_goal_hours, ft_block_level=int(ft_block_level))

    t1, t2, t3, t4 = st.tabs(
        [
            "Nhịp tập trung trực tiếp",
            "Bản đồ nhiệt & OpenAI",
            "Phòng tập trung & Mô phỏng",
            "Thiết bị & Triển khai",
        ]
    )

    with t1:
        render_rescuetime_live_tab(
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
            ft_block_level=int(ft_block_level),
            effective_api_key=effective_key,
            active_user_id=active_user_id,
            user_custom_openai_key=user_key,
        )
    with t2:
        render_openai_coach_tab(
            effective_api_key=effective_key,
            openai_model=openai_model,
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
            active_user_id=active_user_id,
            user_custom_openai_key=user_key,
        )
    with t3:
        # Focus Room runs in the browser iframe — pass ONLY the per-user scoped token, never LIFE_API_KEY.
        render_focus_room_and_simulator_tab(
            backend_url=backend_url,
            api_key=active_token,
            user_id=active_user_id,
            block_level=ft_block_level,
        )
    with t4:
        render_setup_and_deploy_tab(
            backend_url=backend_url,
            active_user_id=active_user_id,
            dashboard_url=dashboard_public_url,
        )


if __name__ == "__main__":
    main()
