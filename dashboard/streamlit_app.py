"""
LifeAnalytics — RescueTime AI Live Dashboard (`@st.fragment(run_every=2)`).

v4.0 Clean-Room REA Parity Edition:
1. Real-Time 2s Live Tracking fed by Native macOS `LifeAnalytics.app` (`macos_app/`),
   CLI `desktop_agent`, and Chrome Extension Manifest V3 (`browser_extension/`).
2. FocusTime Shield Banner when redirected via `?focustime_blocked=1&domain=...`.
3. 2-Level FocusTime Controller (`Level 1: -2 MXH` vs `Level 2: -2 MXH & -1 Chat/Comms`)
   + Daily Review shift metrics (`Distraction shifts/hr`, `Comm shifts/hr`, `Goal Pace`).
4. Official OpenAI `gpt-4o-mini` Smart Context Coach + 35/30/20/15 Simulator.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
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
from ml_engine.openai_service import LEVEL_LABELS, VALID_CATEGORIES  # noqa: E402
from ml_engine.scoring.focus_score import (  # noqa: E402
    calculate_focus_score,
    calculate_productivity_pulse,
)
from web_workspace.focus_room import build_focus_room_html  # noqa: E402

DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
DEFAULT_TIMEZONE = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")
DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

LEVEL_COLORS: dict[str, str] = {
    "+2 Rất Hiệu Quả (Very Productive)": "#2563EB",
    "+1 Hiệu Quả (Productive)": "#06B6D4",
    "0 Trung Tính (Neutral)": "#64748B",
    "-1 Xao Nhãng (Distracting)": "#F59E0B",
    "-2 Rất Xao Nhãng (Very Distracting)": "#EF4444",
}

BADGE_HEX: dict[int, str] = {
    2: "#2563EB",
    1: "#0891B2",
    0: "#475569",
    -1: "#D97706",
    -2: "#DC2626",
}


def live_fragment(run_every_sec: int = 2) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    frag = getattr(st, "fragment", None)
    if callable(frag):
        return frag(run_every=run_every_sec)
    return lambda fn: fn


def resolve_server_openai_key() -> str:
    env_key = os.getenv("OPENAI_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        secret_val = str(st.secrets.get("OPENAI_API_KEY", "")).strip()
        if secret_val:
            return secret_val
    except Exception:
        pass
    return ""


def fmt_duration(seconds: float) -> str:
    sec = int(round(max(0.0, seconds)))
    if sec < 60:
        return f"{sec}s"
    mins, rem_s = divmod(sec, 60)
    hrs, rem_m = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}h {rem_m:02d}m {rem_s:02d}s"
    return f"{mins}m {rem_s:02d}s"


def fmt_clock_hms(seconds: float) -> str:
    sec = int(round(max(0.0, seconds)))
    hrs, rem = divmod(sec, 3600)
    mins, rem_s = divmod(rem, 60)
    return f"{hrs:02d}:{mins:02d}:{rem_s:02d}"


def init_state() -> None:
    if "web_events" not in st.session_state:
        st.session_state["web_events"] = []
    if "last_ai_insight" not in st.session_state:
        st.session_state["last_ai_insight"] = None


def fetch_live_status(backend_url: str, goal_hours: float) -> dict[str, Any] | None:
    try:
        resp = requests.get(
            f"{backend_url}/api/v1/live/status",
            params={"user_id": "local_user", "goal_hours": goal_hours},
            timeout=1.8,
        )
        if resp.ok:
            return resp.json()
    except requests.RequestException:
        pass
    return None


def trigger_focustime(backend_url: str, start: bool, minutes: int = 30, block_level: int = 1) -> None:
    path = "/api/v1/focustime/start" if start else "/api/v1/focustime/stop"
    payload = (
        {"user_id": "local_user", "target_minutes": minutes, "block_level": block_level}
        if start
        else {"user_id": "local_user"}
    )
    try:
        requests.post(f"{backend_url}{path}", json=payload, timeout=2.0)
    except requests.RequestException:
        st.error("Không kết nối được FastAPI Backend để bật/tắt FocusTime.")


def trigger_macos_permissions(backend_url: str) -> bool:
    """Trigger `LifeAnalytics.app` to pop official macOS Accessibility & Automation dialogs."""
    try:
        resp = requests.post(
            f"{backend_url}/api/v1/macos/request-permissions",
            json={"user_id": "local_user", "open_settings_immediately": True},
            timeout=2.5,
        )
        return resp.ok
    except requests.RequestException:
        return False


def refresh_live_ai_nudge(backend_url: str, goal_hours: float, api_key: str = "") -> bool:
    """Force an immediate synchronous refresh of the live AI Smart Suggest card."""
    headers: dict[str, str] = {}
    if api_key:
        headers["X-OpenAI-Api-Key"] = api_key
    try:
        resp = requests.post(
            f"{backend_url}/api/v1/ai/refresh-live-suggestion",
            json={"user_id": "local_user", "goal_hours": goal_hours},
            headers=headers,
            timeout=8.0,
        )
        return resp.ok
    except requests.RequestException:
        return False


def render_focustime_shield_banner_if_redirected() -> None:
    """Show full-width Hyper-Focus Shield screen when native AppleScript / Extension redirects Facebook/MXH."""
    try:
        qp = st.query_params
        if str(qp.get("focustime_blocked", "")) == "1":
            dom = sanitize_text(str(qp.get("domain", "facebook.com")))
            st.markdown(
                f"""
                <div style="background:linear-gradient(135deg,#450a0a 0%,#0f172a 100%);
                            border:2px solid #ef4444;border-radius:18px;padding:28px 24px;
                            text-align:center;margin-bottom:20px;box-shadow:0 16px 40px rgba(239,68,68,0.28);">
                  <div style="font-size:46px;">🛡️</div>
                  <div style="font-size:24px;font-weight:900;color:#fca5a5;margin-top:6px;">
                    HYPER FOCUS ĐANG BẬT — ĐÃ CHẶN CỨNG <code>{dom}</code>!
                  </div>
                  <div style="font-size:15px;color:#e2e8f0;margin-top:10px;">
                    LifeAnalytics đã tự động thu hồi tab xao nhãng để bảo vệ chu kỳ Deep Work của bạn.
                    Hãy quay lại cửa sổ IDE hoặc tài liệu học tập ngay nhé!
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("🚀 Đã Hiểu — Quay Lại Bảng Điều Khiển Tập Trung", type="primary", use_container_width=True):
                st.query_params.clear()
                st.rerun()
    except Exception:
        pass


def render_rescuetime_live_tab(
    backend_url: str,
    daily_goal_hours: float,
    ft_block_level: int,
    effective_api_key: str = "",
) -> None:
    @live_fragment(2)
    def _live_panel() -> None:
        status = fetch_live_status(backend_url, daily_goal_hours)
        if status is None:
            st.warning(
                "⚡ **Chưa kết nối tới FastAPI Live Heartbeat Server (`http://127.0.0.1:8000`):** "
                "Khởi chạy Backend cùng ứng dụng Menu Bar gốc `LifeAnalytics.app` (hoặc `desktop_agent`):"
            )
            st.code(
                "PYTHONPATH=. uvicorn backend.app.main:app --host 127.0.0.1 --port 8000\n"
                "open macos_app/dist/LifeAnalytics.app   # Hoặc: PYTHONPATH=. python3 -m desktop_agent.rescuetime_agent",
                language="bash",
            )
            return

        cur = status["current_activity"]
        today = status["today"]
        ft = status["focustime"]
        perms = status.get("permissions") or {}
        nudge = status.get("live_ai_suggestion") or {}

        if cur["is_tracking"]:
            lvl = int(cur["productivity_level"])
            badge_bg = BADGE_HEX.get(lvl, "#475569")
            state_icon = "💤 ĐANG NGHỈ (IDLE)" if cur["is_idle"] else "🔴 LIVE NOW"
            app_disp = cur["app_name"] or "Desktop"
            ctx_disp = f"{cur['domain']} — {cur['title']}" if cur["domain"] else cur["title"]
            streak_hms = fmt_clock_hms(float(cur["streak_sec"]))
            st.markdown(
                f"""
                <div style="background:linear-gradient(90deg,#0f172a,#1e293b);border:1px solid #334155;
                            border-radius:14px;padding:16px 20px;margin-bottom:12px;
                            display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                  <div>
                    <div style="font-size:12px;color:#94a3b8;font-weight:700;">
                      {state_icon} · Nguồn: <code>{cur['source']}</code> · Idle phần cứng: {cur['idle_seconds']}s
                    </div>
                    <div style="font-size:20px;font-weight:800;color:#f8fafc;margin-top:4px;">
                      🖥️ {app_disp} <span style="color:#38bdf8;font-weight:600;">· {ctx_disp[:85]}</span>
                    </div>
                  </div>
                  <div style="display:flex;align-items:center;gap:12px;">
                    <span style="background:{badge_bg};color:#fff;padding:6px 12px;border-radius:999px;font-weight:700;font-size:13px;">
                      {cur['level_label']} · {cur['category']}
                    </span>
                    <span style="font-family:monospace;font-size:22px;font-weight:800;color:#fbbf24;">
                      ⏱ {streak_hms}
                    </span>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.info(
                "📡 Backend đang chạy (`🟢 Online`), đang chờ nhịp tim đầu tiên từ "
                "`LifeAnalytics.app` (Menu Bar), `desktop_agent`, hoặc **Chrome Extension**..."
            )

        # PROMINENT PROACTIVE REAL-TIME AI SMART SUGGEST CARD (Auto-updates on Tab 1!)
        if nudge:
            ai_prov = str(nudge.get("provider") or "rule_fallback")
            ai_head = sanitize_text(str(nudge.get("headline") or "🤖 AI Coach đang phân tích hoạt động..."))
            ai_body = sanitize_text(str(nudge.get("suggestion") or ""))
            rec_act = str(nudge.get("recommended_action") or "keep_going")

            ai_c1, ai_c2 = st.columns([2.5, 1.0])
            with ai_c1:
                st.markdown(
                    f"""
                    <div style="background:linear-gradient(135deg,#0c4a6e 0%,#1e1b4b 100%);
                                border:1px solid #38bdf8;border-radius:14px;padding:14px 18px;margin-bottom:12px;">
                      <div style="font-size:11px;color:#7dd3fc;font-weight:700;text-transform:uppercase;letter-spacing:0.4px;">
                        🤖 AI Smart Suggest · Tự động theo thời gian thực · <code>{ai_prov}</code>
                      </div>
                      <div style="font-size:16px;font-weight:800;color:#f8fafc;margin-top:4px;">
                        {ai_head}
                      </div>
                      <div style="font-size:13.5px;color:#e2e8f0;margin-top:5px;line-height:1.5;">
                        {ai_body}
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with ai_c2:
                if rec_act == "start_focustime" and not ft["is_active"]:
                    if st.button(
                        "⚡ Làm theo AI: Bật FocusTime 25m",
                        type="primary",
                        use_container_width=True,
                    ):
                        trigger_focustime(backend_url, start=True, minutes=25, block_level=ft_block_level)
                        st.rerun()
                if st.button("🔄 Gợi ý mới từ AI", use_container_width=True):
                    refresh_live_ai_nudge(backend_url, daily_goal_hours, effective_api_key)
                    st.rerun()

        # 1-Click macOS Accessibility & Browser URL Automation Permission Bar
        ax_val = perms.get("ax_trusted")
        auto_val = str(perms.get("automation_status") or "unknown")
        ax_badge = "🟢 Đã bật" if ax_val is True else ("🟠 Cần bật" if ax_val is False else "⚪ Đang dò")
        auto_ok = auto_val in {"granted", "granted_or_idle"}
        auto_badge = (
            "🟢 Đã bật"
            if auto_ok
            else ("🔴 Bị tắt trong Cài đặt" if auto_val == "denied" else "🟠 Cần bấm Allow")
        )
        needs_perm_attention = (ax_val is False) or (not auto_ok and auto_val != "unknown")

        with st.expander(
            f"🔐 Trạng Thái Quyền macOS (Accessibility: {ax_badge} · Browser URL Automation: {auto_badge})",
            expanded=needs_perm_attention,
        ):
            p_col1, p_col2 = st.columns([1.8, 1.2])
            with p_col1:
                st.markdown(
                    f"- **Đọc tiêu đề cửa sổ (`Accessibility`):** **{ax_badge}**\n"
                    f"- **Đọc URL Tab Chrome / Safari / Arc (`Automation`):** **{auto_badge}** (`{auto_val}`)\n"
                    "- *Mẹo:* Khi chưa bật Automation, `LifeAnalytics.app` vẫn tự động suy luận tên trang từ tiêu đề cửa sổ `AXTitle`!"
                )
            with p_col2:
                if st.button(
                    "🔓 Bấm Cấp Quyền Tự Động (Mở Hộp Thoại Allow & Cài Đặt macOS)",
                    type="primary" if needs_perm_attention else "secondary",
                    use_container_width=True,
                ):
                    if trigger_macos_permissions(backend_url):
                        st.toast(
                            "Đã gửi lệnh tới LifeAnalytics.app! Hãy bấm 'Allow / Cho phép' hoặc bật công tắc trong System Settings vừa mở.",
                            icon="🔓",
                        )
                    else:
                        st.error("Không gửi được yêu cầu tới Backend.")

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric(
            "Productivity Pulse",
            f"{today['productivity_pulse']:.0f} / 100",
            delta=today["pulse_band"],
        )
        k2.metric(
            "Focus Work (+2 & +1)",
            fmt_duration(today["focus_work_sec"]),
            delta=today.get("goal_pace_message", "On pace"),
        )
        k3.metric(
            "Distraction Shifts / hr",
            f"{today.get('distraction_shifts_per_hour', 0.0):.1f}/hr",
            delta=f"{today.get('focus_sessions_completed', 0)} Focus Sessions",
        )
        k4.metric(
            "Comm Shifts / hr",
            f"{today.get('comm_shifts_per_hour', 0.0):.1f}/hr",
            delta=f"{today['context_switches']} tổng chuyển đổi",
        )
        k5.metric(
            "Thời Gian Xao Nhãng",
            fmt_duration(today["distracting_sec"]),
            delta=f"Focus Score: {today['focus_score']:.1f}",
        )

        goal_sec = max(1.0, daily_goal_hours * 3600.0)
        prog_ratio = min(1.0, float(today["focus_work_sec"]) / goal_sec)
        prog_col, ft_col = st.columns([2.2, 1.0])
        with prog_col:
            st.progress(
                prog_ratio,
                text=(
                    f"🎯 Tiến độ Focus Work: **{fmt_duration(today['focus_work_sec'])}** / "
                    f"**{daily_goal_hours:.1f}h** ({prog_ratio * 100:.1f}% · **{today.get('goal_pace_message', 'On pace')}** — cập nhật mỗi 2 giây!)"
                ),
            )
        with ft_col:
            blocked_cnt = int(ft.get("blocked_attempts", 0))
            if ft["is_active"]:
                if st.button(
                    f"⏹ Dừng Hyper Focus L{ft.get('block_level', 1)} ({fmt_duration(ft['remaining_sec'])} · Đã chặn {blocked_cnt})",
                    type="primary",
                    use_container_width=True,
                ):
                    trigger_focustime(backend_url, start=False)
                    st.rerun()
            else:
                lbl = "Facebook, TikTok, MXH" if ft_block_level == 1 else "MXH & Chat/Zalo"
                if st.button(
                    f"🛡️ Bật Hyper Focus 30m (Chặn cứng {lbl})",
                    type="primary",
                    use_container_width=True,
                ):
                    trigger_focustime(backend_url, start=True, minutes=30, block_level=ft_block_level)
                    st.rerun()

        g_col, b_col = st.columns([1.0, 1.45])
        with g_col:
            fig_pulse = go.Figure(
                go.Indicator(
                    mode="gauge+number",
                    value=today["productivity_pulse"],
                    title={"text": f"Productivity Pulse · {today['pulse_band']}"},
                    gauge={
                        "axis": {"range": [0, 100]},
                        "bar": {"color": "#2563EB"},
                        "steps": [
                            {"range": [0, 45], "color": "#FEE2E2"},
                            {"range": [45, 60], "color": "#FEF3C7"},
                            {"range": [60, 75], "color": "#DBEAFE"},
                            {"range": [75, 100], "color": "#D1FAE5"},
                        ],
                    },
                )
            )
            fig_pulse.update_layout(height=275, margin=dict(t=40, b=10, l=20, r=20))
            st.plotly_chart(fig_pulse, use_container_width=True)

        with b_col:
            fl = today["five_level_breakdown"]
            lvl_rows = [
                {"Mức RescueTime": "+2 Rất Hiệu Quả (Very Productive)", "Phút": round(fl["level_plus_2_sec"] / 60.0, 2)},
                {"Mức RescueTime": "+1 Hiệu Quả (Productive)", "Phút": round(fl["level_plus_1_sec"] / 60.0, 2)},
                {"Mức RescueTime": "0 Trung Tính (Neutral)", "Phút": round(fl["level_0_sec"] / 60.0, 2)},
                {"Mức RescueTime": "-1 Xao Nhãng (Distracting)", "Phút": round(fl["level_minus_1_sec"] / 60.0, 2)},
                {"Mức RescueTime": "-2 Rất Xao Nhãng (Very Distracting)", "Phút": round(fl["level_minus_2_sec"] / 60.0, 2)},
            ]
            fig_lvls = px.bar(
                pd.DataFrame(lvl_rows),
                x="Phút",
                y="Mức RescueTime",
                orientation="h",
                color="Mức RescueTime",
                color_discrete_map=LEVEL_COLORS,
                title="Phân Bổ 5 Mức Hiệu Suất RescueTime (+2 đến -2)",
            )
            fig_lvls.update_layout(height=275, margin=dict(t=40, b=10, l=10, r=10), showlegend=False)
            st.plotly_chart(fig_lvls, use_container_width=True)

        st.subheader("🏆 Top Ứng Dụng & Trang Web Thực Tế Hôm Nay")
        top_list = today["top_activities"]
        if top_list:
            top_df = pd.DataFrame(
                [
                    {
                        "Ứng dụng / Website": item["name"],
                        "Nguồn App": item["app_name"],
                        "Danh mục": item["category"],
                        "Điểm RescueTime": item["level_label"],
                        "Thời lượng": fmt_duration(item["duration_sec"]),
                        "Tỷ trọng (%)": item["share_pct"],
                    }
                    for item in top_list
                ]
            )
            st.dataframe(top_df, use_container_width=True, hide_index=True)
        else:
            st.caption("Chưa có ứng dụng nào được ghi nhận trong ngày hôm nay.")

    _live_panel()

    with st.expander("🚫 Danh Sách Chặn Hyper Focus (Tự động khóa Game macOS, Chess, MXH & Tuỳ chỉnh)"):
        st.markdown(
            "- **Khóa tự động 100% Game macOS (`LSApplicationCategoryType`):** Mọi ứng dụng thuộc nhóm `games` / `board-games` / `entertainment` (như **Chess**, **Steam**, **Roblox**, **Minecraft**, **Apple Arcade**, **TV**) đều tự động bị thu ẩn (`hide()`) và bật Khiên khóa toàn màn hình trong `< 0.6s`!\n"
            "- **Khóa tự động Web Game & MXH:** `facebook.com`, `tiktok.com`, `instagram.com`, `threads.net`, `youtube.com/shorts`, `chess.com`, `lichess.org`, `poki.com`, `roblox.com`, `netflix.com`..."
        )
        bc1, bc2 = st.columns([2.4, 1.0])
        custom_blk = bc1.text_input(
            "➕ Khóa thêm App hoặc Website bất kỳ khi bật Hyper Focus (vd: `Chess`, `Music`, `vnexpress.net`)",
            value="",
        )
        if bc2.button("🛡️ Thêm Vào Danh Sách Khóa", use_container_width=True) and custom_blk.strip():
            try:
                rb = requests.post(
                    f"{backend_url}/api/v1/focustime/blocklist",
                    json={"user_id": "local_user", "target_app_or_domain": custom_blk.strip()},
                    timeout=2.5,
                )
                if rb.ok:
                    st.success(f"Đã thêm `{custom_blk.strip()}` vào danh sách khóa cứng Hyper Focus!")
            except requests.RequestException:
                st.error("Backend hiện đang ngoại tuyến.")

    with st.expander("⚙️ Tuỳ Chỉnh Điểm Hiệu Suất Ứng Dụng / Website (-2 đến +2 Như RescueTime)"):
        rc1, rc2, rc3, rc4 = st.columns([1.6, 1.2, 1.2, 0.9])
        pat_in = rc1.text_input("Tên App hoặc Domain (ví dụ: `reddit.com`, `Slack`, `Preview`)", value="")
        lvl_in = rc2.selectbox(
            "Mức RescueTime",
            options=[2, 1, 0, -1, -2],
            format_func=lambda v: LEVEL_LABELS[v],
            index=1,
        )
        cat_in = rc3.selectbox("Danh mục", options=list(VALID_CATEGORIES), index=2)
        if rc4.button("💾 Lưu Quy Tắc", use_container_width=True) and pat_in.strip():
            try:
                r = requests.post(
                    f"{backend_url}/api/v1/rules/override",
                    json={
                        "user_id": "local_user",
                        "pattern": pat_in.strip(),
                        "productivity_level": int(lvl_in),
                        "category": cat_in,
                    },
                    timeout=2.5,
                )
                if r.ok:
                    st.success(f"Đã cập nhật `{pat_in.strip()}` → **{LEVEL_LABELS[int(lvl_in)]}**!")
            except requests.RequestException:
                st.error("Backend hiện đang ngoại tuyến.")


def render_openai_coach_tab(
    effective_api_key: str,
    openai_model: str,
    backend_url: str,
    daily_goal_hours: float,
) -> None:
    st.subheader("🤖 Cố Vấn Hiệu Suất OpenAI (`gpt-4o-mini`) & Đồng Bộ Đa Nguồn")

    live_status = fetch_live_status(backend_url, daily_goal_hours)
    live_top = live_status["today"]["top_activities"] if live_status else []

    col_gh, col_up = st.columns(2)
    with col_gh:
        gh_user = st.text_input("🐙 Đồng bộ thêm sự kiện Coding thật từ GitHub Username", placeholder="hungdata")
        if st.button("🔄 Nạp GitHub Public Events", use_container_width=True) and gh_user.strip():
            gh_evs = fetch_github_coding_events(gh_user.strip())
            if gh_evs:
                st.session_state["web_events"] = clean_web_events(
                    st.session_state["web_events"] + gh_evs, tz_name=DEFAULT_TIMEZONE
                )
                st.success(f"Đã nạp {len(gh_evs)} sự kiện GitHub thực tế!")
            else:
                st.info("Không tìm thấy sự kiện Push/PR công khai mới.")

    with col_up:
        uploaded = st.file_uploader("📅 Hoặc tải lên lịch học `.ics` / `.csv`", type=["ics", "csv"])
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
                st.success(f"Đã nạp {len(parsed)} sự kiện lịch học!")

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
        st.info("Hãy mở `LifeAnalytics.app` / `desktop_agent` hoặc đồng bộ GitHub / Web Focus Room để phân tích.")
        return

    pulse_res = calculate_productivity_pulse(combined_sessions)
    summary = summarize_web_behavior(combined_sessions, tz_name=DEFAULT_TIMEZONE)
    score_res = calculate_focus_score(
        study_hours=pulse_res["focus_work_sec"] / 3600.0,
        study_goal_hours=daily_goal_hours,
        avg_session_min=45.0,
        social_media_hours=pulse_res["distracting_sec"] / 3600.0,
        tab_switches=summary["tab_switches"],
    )

    heatmap = build_7x24_study_heatmap(combined_sessions, tz_name=DEFAULT_TIMEZONE)
    fig_heat = go.Figure(
        go.Heatmap(
            z=heatmap,
            x=[f"{h:02d}h" for h in range(24)],
            y=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            colorscale="YlGnBu",
            colorbar=dict(title="Phút"),
        )
    )
    fig_heat.update_layout(title="Bản Đồ Nhiệt Học Tập & Lập Trình (7 Ngày × 24 Giờ)", height=290, margin=dict(t=40, b=15))
    st.plotly_chart(fig_heat, use_container_width=True)

    if st.button("✨ Phân Tích Cá Nhân Hóa Bằng OpenAI", type="primary", use_container_width=True):
        with st.spinner("Đang lọc PII và gửi tóm tắt RescueTime tới OpenAI..."):
            st.session_state["last_ai_insight"] = generate_non_causal_insights(
                metrics_summary={
                    "study_hours": round(pulse_res["focus_work_sec"] / 3600.0, 2),
                    "study_goal_hours": daily_goal_hours,
                    "productivity_pulse": pulse_res["pulse_score"],
                    "tab_switches": summary["tab_switches"],
                    "peak_window": summary["peak_window"],
                },
                focus_breakdown=score_res.to_dict(),
                sessions=combined_sessions,
                api_key=effective_api_key,
                model=openai_model,
            )

    if st.session_state["last_ai_insight"]:
        ins = st.session_state["last_ai_insight"]
        st.success(f"Nguồn cố vấn: `{ins['provider']}` (`{ins['model']}`)")
        st.markdown(ins["insight_markdown"])


def render_focus_room_and_simulator_tab(backend_url: str) -> None:
    st.subheader("⏱️ Phòng Học Trực Tuyến Trên Trình Duyệt (W3C Page Visibility API)")
    c1, c2 = st.columns([2.2, 1.0])
    task_name = c1.text_input("Đầu việc cần tập trung", value="Giải thuật & Thiết kế Hệ thống")
    target_m = c2.number_input("Thời lượng Pomodoro (phút)", min_value=5, max_value=180, value=25, step=5)
    components.html(
        build_focus_room_html(
            task_title=task_name,
            category="Coding",
            target_minutes=int(target_m),
            backend_url=backend_url,
        ),
        height=300,
    )
    if st.button("➕ Lưu nhanh phiên 25 phút vào danh sách phân tích"):
        ev = normalize_web_focus_session(
            {
                "task_title": sanitize_text(task_name),
                "category": "Coding",
                "active_duration_sec": float(target_m) * 60.0,
            }
        )
        st.session_state["web_events"] = clean_web_events(st.session_state["web_events"] + [ev])
        st.success("Đã ghi nhận phiên học!")

    st.divider()
    st.subheader("🧮 Mô Phỏng Toán Học Focus Score (35% / 30% / 20% / 15%)")
    s1, s2 = st.columns(2)
    with s1:
        sim_study = st.slider("Giờ Focus Work thực tế (giờ)", 0.0, 12.0, 4.5, 0.25)
        sim_goal = st.slider("Mục tiêu ngày (giờ)", 0.5, 12.0, 5.0, 0.5)
        sim_sess = st.slider("Phiên tập trung liên tục TB (phút)", 5, 120, 45, 5)
        sim_switches = st.slider("Số lần chuyển ngữ cảnh / mở MXH", 0, 40, 4, 1)
    with s2:
        w1 = st.slider("w1 — Đạt mục tiêu giờ học (%)", 0, 100, 35, 5)
        w2 = st.slider("w2 — Độ liền mạch Deep Work (%)", 0, 100, 30, 5)
        w3 = st.slider("w3 — Kỷ luật chống xao nhãng (%)", 0, 100, 20, 5)
        w4 = st.slider("w4 — Hoàn thành đầu việc (%)", 0, 100, 15, 5)

    sim = calculate_focus_score(
        study_hours=sim_study,
        study_goal_hours=sim_goal,
        avg_session_min=float(sim_sess),
        social_media_hours=0.5,
        tab_switches=sim_switches,
        weights=(w1 / 100.0, w2 / 100.0, w3 / 100.0, w4 / 100.0),
    )
    st.metric("Điểm Focus Score Mô Phỏng", f"{sim.total_score:.1f} / 100", delta=sim.band_label)


def render_setup_and_deploy_tab() -> None:
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("### 🍎 1. Chạy Native macOS Menu Bar App (`LifeAnalytics.app`)")
        st.markdown(
            "Ứng dụng Swift/SwiftUI gốc chạy trên thanh Menu Bar (`LSUIElement = true`), tích hợp "
            "**22 trình duyệt WebKit & Chromium không cần cài Extension** và khiên **FocusTime 2 cấp độ**:"
        )
        st.code(
            "bash macos_app/build_app.sh\n"
            "open macos_app/dist/LifeAnalytics.app",
            language="bash",
        )
        st.markdown("### 🧩 2. Hoặc cài Chrome / Brave / Edge Extension (`browser_extension/`)")
        st.markdown(
            "Mở `chrome://extensions` → Bật **Developer mode** → **Load unpacked** → Chọn `browser_extension/`."
        )

    with c2:
        st.markdown("### ☁️ 3. Deploy Website Công Khai Miễn Phí (Giấu Kín OpenAI Key)")
        st.markdown(
            "- **Streamlit Cloud (`share.streamlit.io`)**: Chọn `dashboard/streamlit_app.py`, dán `OPENAI_API_KEY` vào **Secrets**.\n"
            "- **Render Blueprint (`render.yaml`)**: Kết nối repo GitHub, điền `OPENAI_API_KEY` vào biến bảo mật phía server."
        )
        st.markdown("### 🛡️ 4. Kiểm Thử Bộ Lọc Ẩn Danh PII & Khoá Bí Mật")
        sample = st.text_input(
            "Chuỗi kiểm thử:",
            value="https://github.com/login/oauth?access_token=gho_secret999 user@university.edu.vn",
        )
        st.code(sanitize_text(sample), language="text")


def main() -> None:
    st.set_page_config(
        page_title="LifeAnalytics — Native macOS & RescueTime AI",
        page_icon="⚡",
        layout="wide",
    )
    init_state()
    render_focustime_shield_banner_if_redirected()

    st.title("⚡ LifeAnalytics — Native macOS Menu Bar Agent, RescueTime AI & FocusTime")
    st.caption(
        "Native Swift Menu Bar App (22 Trình duyệt AppleScript) + Chrome Extension MV3 · "
        "Cập nhật trực tiếp 2 giây (Không trễ 5 phút!) · 2-Level FocusTime · OpenAI gpt-4o-mini"
    )

    server_key = resolve_server_openai_key()
    with st.sidebar:
        st.header("⚙️ Điều Khiển RescueTime AI")
        backend_url = st.text_input("FastAPI Live Server URL", value=DEFAULT_BACKEND_URL).rstrip("/")
        daily_goal_hours = st.slider("Mục tiêu Focus Work mỗi ngày (giờ)", 1.0, 12.0, 4.0, 0.5)
        ft_block_level = st.radio(
            "Cấp độ Khiên FocusTime",
            options=[1, 2],
            format_func=lambda v: (
                "Level 1: Standard — Chặn MXH (-2)"
                if v == 1
                else "Level 2: Strict — Chặn cả MXH & Chat (-1 & -2)"
            ),
            index=0,
        )

        st.divider()
        if server_key:
            st.success("🟢 OpenAI Key: Đã cấu hình sẵn trên Server")
        user_key = st.text_input("🔑 OpenAI API Key (gpt-4o-mini)", value="", type="password").strip()
        openai_model = st.selectbox("Mô hình OpenAI", options=[DEFAULT_OPENAI_MODEL, "gpt-4o"], index=0)

    effective_key = user_key or server_key

    t1, t2, t3, t4 = st.tabs(
        [
            "🔴 RescueTime Live Dashboard & Productivity Pulse",
            "🤖 OpenAI Smart Coach & Deep Analytics",
            "⏱️ Web Focus Room & Simulator",
            "🍎 Native macOS App, Extension & Deploy Cloud",
        ]
    )

    with t1:
        render_rescuetime_live_tab(
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
            ft_block_level=int(ft_block_level),
            effective_api_key=effective_key,
        )
    with t2:
        render_openai_coach_tab(
            effective_api_key=effective_key,
            openai_model=openai_model,
            backend_url=backend_url,
            daily_goal_hours=daily_goal_hours,
        )
    with t3:
        render_focus_room_and_simulator_tab(backend_url=backend_url)
    with t4:
        render_setup_and_deploy_tab()


if __name__ == "__main__":
    main()
