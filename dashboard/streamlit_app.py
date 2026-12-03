"""
LifeAnalytics — 100% Pure-Web Personal Data Intelligence & OpenAI Study Coach.

Zero Desktop/Mobile App Installation Required:
- Runs directly in any browser (Streamlit Community Cloud, Render, Docker, or Local Web).
- Collects real Web Focus Room sessions (`Page Visibility API`), real GitHub Public Coding
  Events (`api.github.com`), and real uploaded `.ics` / `.csv` study schedules.
- Integrates official OpenAI API (`gpt-4o-mini`) via server-side `OPENAI_API_KEY` or
  masked user session key, with strict PII scrubbing and zero hardcoded secrets.
"""

from __future__ import annotations

import os
import sys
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
from data_pipeline.fusion.interval_merger import merge_web_intervals  # noqa: E402
from ml_engine.analytics.web_stats import (  # noqa: E402
    build_7x24_study_heatmap,
    summarize_web_behavior,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights  # noqa: E402
from ml_engine.openai_service import OpenAIStudyCoach  # noqa: E402
from ml_engine.scoring.focus_score import calculate_focus_score  # noqa: E402
from web_workspace.focus_room import build_focus_room_html  # noqa: E402

DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
DEFAULT_TIMEZONE = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")
DEFAULT_OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

CATEGORY_COLORS: dict[str, str] = {
    "Coding": "#2563EB",
    "Education": "#10B981",
    "Productivity": "#06B6D4",
    "Social Media": "#EF4444",
    "Entertainment": "#F59E0B",
    "Personal": "#8B5CF6",
    "Other": "#64748B",
}


def resolve_server_openai_key() -> str:
    """Load `OPENAI_API_KEY` from server environment or Streamlit Cloud Secrets safely."""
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


def init_web_state() -> None:
    if "web_events" not in st.session_state:
        st.session_state["web_events"] = []
    if "last_ai_insight" not in st.session_state:
        st.session_state["last_ai_insight"] = None


def append_deduplicated_events(new_events: list[dict[str, Any]], backend_url: str = "") -> int:
    """Clean and merge new real Web events into session state (and optional FastAPI backend)."""
    if not new_events:
        return 0
    existing: list[dict[str, Any]] = st.session_state["web_events"]
    combined = clean_web_events(existing + new_events, tz_name=DEFAULT_TIMEZONE)
    added = max(0, len(combined) - len(existing))
    st.session_state["web_events"] = combined

    if backend_url and added > 0:
        try:
            api_events = [
                {
                    "idempotency_key": ev["idempotency_key"],
                    "source": ev.get("source", "web_focus_room"),
                    "title": ev.get("title", "Web Study"),
                    "category": ev.get("category", "Education"),
                    "url": ev.get("url", ""),
                    "start_time": ev["start_ts"],
                    "end_time": ev["end_ts"],
                    "duration_sec": float(ev["duration_sec"]),
                    "hidden_duration_sec": float(ev.get("hidden_duration_sec", 0.0)),
                    "tab_switches": int(ev.get("tab_switches", 0)),
                    "is_passive_reading": bool(ev.get("is_passive_reading", False)),
                }
                for ev in new_events[:200]
            ]
            requests.post(
                f"{backend_url}/api/v1/events/ingest",
                json={"events": api_events},
                timeout=2.5,
            )
        except requests.RequestException:
            pass

    return added


def render_focus_room_and_sources_tab(
    effective_api_key: str,
    openai_model: str,
    backend_url: str,
) -> None:
    """Render Tab 1: Live Browser Focus Room + 1-Click GitHub Sync + ICS/CSV Upload."""
    st.subheader("⏱️ Phòng Học Trực Tuyến Ngay Trên Trình Duyệt (Zero-Install Web Focus Room)")
    st.caption(
        "Sử dụng chuẩn W3C `Page Visibility API` (`visibilitychange` & `blur`/`focus`) để tự động đếm "
        "thời gian tập trung thực tế và số lần bạn chuyển sang tab khác ngay trên Chrome / Safari / Edge."
    )

    cfg_c1, cfg_c2, cfg_c3 = st.columns([2.0, 1.0, 1.0])
    live_title = cfg_c1.text_input(
        "Tên đầu việc đang tập trung",
        value="Thiết kế Hệ thống Web & Giải thuật",
    )
    live_cat = cfg_c2.selectbox(
        "Danh mục dự kiến",
        options=list(CATEGORY_COLORS.keys()),
        index=1,
    )
    live_target_min = cfg_c3.number_input(
        "Thời lượng mục tiêu (phút)",
        min_value=5,
        max_value=180,
        value=25,
        step=5,
    )

    components.html(
        build_focus_room_html(
            task_title=live_title,
            category=live_cat,
            target_minutes=int(live_target_min),
            backend_url=backend_url,
        ),
        height=305,
    )

    with st.expander("➕ Ghi nhận nhanh phiên học Web vừa hoàn thành vào Bảng phân tích", expanded=True):
        f1, f2, f3, f4 = st.columns([1.2, 1.0, 1.0, 1.1])
        rec_active_min = f1.number_input("Số phút tập trung thực tế", min_value=1, max_value=300, value=25)
        rec_hidden_min = f2.number_input("Số phút khuất tab (Idle)", min_value=0, max_value=120, value=0)
        rec_switches = f3.number_input("Số lần rời tab", min_value=0, max_value=100, value=1)
        rec_passive = f4.checkbox("Đọc PDF / Xem bài giảng", value=False)

        if st.button("✅ Ghi nhận phiên học vừa hoàn thành", use_container_width=True):
            coach = OpenAIStudyCoach(api_key=effective_api_key, model=openai_model)
            auto_cat = coach.classify_activity(live_title)["category"]
            chosen_cat = live_cat if live_cat != "Other" else auto_cat
            norm_ev = normalize_web_focus_session(
                {
                    "task_title": sanitize_text(live_title),
                    "category": chosen_cat,
                    "active_duration_sec": float(rec_active_min) * 60.0,
                    "hidden_duration_sec": float(rec_hidden_min) * 60.0,
                    "tab_switches": int(rec_switches),
                    "is_passive_reading": rec_passive,
                    "end_ts": datetime.now(timezone.utc).isoformat(),
                }
            )
            added = append_deduplicated_events([norm_ev], backend_url=backend_url)
            if added:
                st.success(f"Đã lưu phiên học **{live_title}** ({chosen_cat}) vào phiên Web hiện tại!")
            else:
                st.info("Phiên học này đã tồn tại (được chống trùng bởi `idempotency_key`).")

    st.divider()
    col_gh, col_up = st.columns(2)

    with col_gh:
        st.markdown("### 🐙 Đồng Bộ Hoạt Động Lập Trình Thực Từ GitHub Web API")
        gh_user = st.text_input(
            "Nhập GitHub Username công khai (ví dụ: `hungdata` hoặc tài khoản của bạn)",
            placeholder="hungdata",
        )
        if st.button("🔄 Đồng bộ sự kiện Coding thật từ GitHub", use_container_width=True):
            if not gh_user.strip():
                st.warning("Vui lòng nhập GitHub Username trước khi đồng bộ.")
            else:
                with st.spinner(f"Đang tải sự kiện thực từ api.github.com/users/{gh_user.strip()}..."):
                    gh_events = fetch_github_coding_events(gh_user.strip())
                if not gh_events:
                    st.info(
                        f"Không tìm thấy Push/PR công khai gần đây cho `{gh_user.strip()}` "
                        "(hoặc chạm giới hạn rate-limit GitHub API). Tuyệt đối không sinh dữ liệu giả."
                    )
                else:
                    added = append_deduplicated_events(gh_events, backend_url=backend_url)
                    st.success(
                        f"Đã nạp **{len(gh_events)}** sự kiện GitHub thực tế (**+{added}** sự kiện mới)!"
                    )

    with col_up:
        st.markdown("### 📅 Tải Lên Lịch Học Thực Tế (`.ics` Google Calendar / `.csv`)")
        uploaded = st.file_uploader(
            "Chọn file `.ics` xuất từ Google Calendar hoặc `.csv` nhật ký học tập",
            type=["ics", "csv"],
        )
        if uploaded is not None:
            raw_text = uploaded.getvalue().decode("utf-8", errors="ignore")
            parsed = (
                parse_calendar_ics(raw_text)
                if uploaded.name.lower().endswith(".ics")
                else parse_study_csv(raw_text)
            )
            if parsed:
                added = append_deduplicated_events(parsed, backend_url=backend_url)
                st.success(f"Đã phân tích **{len(parsed)}** bản ghi thực tế (**+{added}** sự kiện mới)!")
            else:
                st.warning("File chưa có sự kiện hợp lệ theo chuẩn `.ics` (`VEVENT`) hoặc `.csv`.")


def render_analytics_and_openai_tab(
    effective_api_key: str,
    openai_model: str,
    daily_goal_hours: float,
) -> None:
    """Render Tab 2: Real Web Behavioral Analytics & Personalized OpenAI Study Coach."""
    events: list[dict[str, Any]] = st.session_state["web_events"]
    if not events:
        st.info(
            "**Chưa có phiên học nào trong phiên trình duyệt hiện tại (Strict Real-Data Policy):** "
            "Hãy sang **Tab 1 (Phòng Học Trực Tuyến)** để ghi nhận 1 phiên học, đồng bộ GitHub Username thật, "
            "hoặc tải lên lịch học `.ics`/`.csv` để mở khoá toàn bộ biểu đồ và Cố vấn OpenAI!"
        )
        return

    fused = merge_web_intervals(events)
    summary = summarize_web_behavior(events, tz_name=DEFAULT_TIMEZONE)
    prod_events = [e for e in events if e.get("category") in ("Coding", "Education", "Productivity")]
    avg_sess_min = (
        (sum(float(e["duration_sec"]) for e in prod_events) / 60.0 / len(prod_events))
        if prod_events
        else 0.0
    )

    score_res = calculate_focus_score(
        study_hours=summary["study_hours"],
        study_goal_hours=daily_goal_hours,
        avg_session_min=avg_sess_min,
        social_media_hours=summary["social_media_hours"],
        tab_switches=summary["tab_switches"],
        completed_goals=1 if summary["study_hours"] >= daily_goal_hours else 0,
        total_goals=1,
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Giờ Học & Code Thực Tế",
        f"{summary['study_hours']:.2f} giờ",
        delta=f"Mục tiêu: {daily_goal_hours:.1f}h",
    )
    k2.metric(
        "Web Focus Score",
        f"{score_res.total_score:.1f} / 100",
        delta=score_res.band_label,
    )
    k3.metric(
        "Khung Giờ Vàng",
        summary["peak_window"],
        delta=f"{summary['session_count']} sự kiện Web",
    )
    k4.metric(
        "Chuyển Tab & Chồng Lấn",
        f"{summary['tab_switches']} lần rời tab",
        delta=f"Gộp trùng: {fused['overlap_sec'] / 60.0:.1f} phút",
    )

    c_left, c_right = st.columns([1.05, 1.35])
    df = pd.DataFrame(events)
    df["minutes"] = df["duration_sec"].astype(float) / 60.0

    with c_left:
        st.subheader("Phân Bổ Danh Mục Hoạt Động Web")
        cat_df = df.groupby("category", as_index=False)["minutes"].sum()
        fig_pie = px.pie(
            cat_df,
            names="category",
            values="minutes",
            hole=0.52,
            color="category",
            color_discrete_map=CATEGORY_COLORS,
        )
        fig_pie.update_layout(height=320, margin=dict(t=20, b=20, l=10, r=10), showlegend=False)
        fig_pie.update_traces(textinfo="percent+label")
        st.plotly_chart(fig_pie, use_container_width=True)

    with c_right:
        st.subheader("Bản Đồ Nhiệt Học Tập & Lập Trình Trên Web (7 × 24)")
        heatmap = build_7x24_study_heatmap(events, tz_name=DEFAULT_TIMEZONE)
        fig_heat = go.Figure(
            go.Heatmap(
                z=heatmap,
                x=[f"{h:02d}h" for h in range(24)],
                y=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                colorscale="YlGnBu",
                colorbar=dict(title="Phút"),
            )
        )
        fig_heat.update_layout(height=320, margin=dict(t=20, b=20, l=10, r=10))
        st.plotly_chart(fig_heat, use_container_width=True)

    st.divider()
    st.subheader("🤖 Cố Vấn Học Tập Cá Nhân Hóa Bằng OpenAI (`gpt-4o-mini`)")
    if st.button("✨ Phân Tích Cá Nhân Hóa Bằng OpenAI", type="primary", use_container_width=True):
        with st.spinner("Đang ẩn danh hoá PII và tổng hợp khuyến nghị từ dữ liệu thực tế..."):
            st.session_state["last_ai_insight"] = generate_non_causal_insights(
                metrics_summary={**summary, "study_goal_hours": daily_goal_hours},
                focus_breakdown=score_res.to_dict(),
                sessions=events,
                api_key=effective_api_key,
                model=openai_model,
            )

    if st.session_state["last_ai_insight"]:
        ins = st.session_state["last_ai_insight"]
        st.success(f"**Nguồn phân tích:** `{ins['provider']}` (`{ins['model']}`)")
        st.markdown(ins["insight_markdown"])

    with st.expander("Xem danh sách sự kiện Web thực tế đã qua làm sạch & gộp khoảng"):
        show_cols = ["start_ts", "source", "category", "title", "minutes", "tab_switches"]
        st.dataframe(df[show_cols].sort_values("start_ts", ascending=False), use_container_width=True)


def render_focus_score_simulator_tab() -> None:
    """Render Tab 3: Interactive 35/30/20/15 Focus Score Mathematical Explorer."""
    st.warning(
        "🧮 **Trình Mô Phỏng Công Thức Toán Học (Mathematical Formula Explorer):** "
        "Dùng để khảo sát độ nhạy của công thức **Focus Score (35% / 30% / 20% / 15%)** — "
        "mọi thông số do bạn kéo thanh trượt, tách biệt hoàn toàn với dữ liệu phiên học thực."
    )
    st.latex(
        r"\text{FocusScore} = w_1 S_{\text{study}} + w_2 S_{\text{continuity}} "
        r"+ w_3 S_{\text{discipline}} + w_4 S_{\text{goals}} \in [0, 100]"
    )

    c1, c2 = st.columns([1.2, 1.0])
    with c1:
        sim_study = st.slider("Giờ học & code trên Web (giờ)", 0.0, 14.0, 4.5, 0.25)
        sim_goal = st.slider("Mục tiêu giờ học ngày (giờ)", 0.5, 12.0, 5.0, 0.5)
        sim_sess = st.slider("Thời lượng TB mỗi phiên không rời tab (phút)", 5, 120, 45, 5)
        sim_social = st.slider("Giờ mở tab mạng xã hội / giải trí (giờ)", 0.0, 8.0, 0.75, 0.25)
        sim_switches = st.slider("Tổng số lần chuyển tab gây xao nhãng (lần)", 0, 40, 4, 1)
    with c2:
        w1 = st.slider("w1 — Đạt mục tiêu giờ học (%)", 0, 100, 35, 5)
        w2 = st.slider("w2 — Độ liền mạch phiên tập trung (%)", 0, 100, 30, 5)
        w3 = st.slider("w3 — Kỷ luật hạn chế chuyển tab (%)", 0, 100, 20, 5)
        w4 = st.slider("w4 — Hoàn thành mục tiêu ngày (%)", 0, 100, 15, 5)

    sim_res = calculate_focus_score(
        study_hours=sim_study,
        study_goal_hours=sim_goal,
        avg_session_min=float(sim_sess),
        social_media_hours=sim_social,
        tab_switches=sim_switches,
        completed_goals=3,
        total_goals=4,
        weights=(w1 / 100.0, w2 / 100.0, w3 / 100.0, w4 / 100.0),
    )

    g_col, curve_col = st.columns([1.0, 1.25])
    with g_col:
        fig_gauge = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=sim_res.total_score,
                title={"text": f"Focus Score — {sim_res.band_label}"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "bar": {"color": "#2563EB"},
                    "steps": [
                        {"range": [0, 50], "color": "#FEE2E2"},
                        {"range": [50, 70], "color": "#FEF3C7"},
                        {"range": [70, 85], "color": "#DBEAFE"},
                        {"range": [85, 100], "color": "#D1FAE5"},
                    ],
                },
            )
        )
        fig_gauge.update_layout(height=290, margin=dict(t=40, b=10, l=20, r=20))
        st.plotly_chart(fig_gauge, use_container_width=True)

    with curve_col:
        xs = list(range(0, 31, 2))
        ys = [
            calculate_focus_score(
                study_hours=sim_study,
                study_goal_hours=sim_goal,
                avg_session_min=float(sim_sess),
                social_media_hours=sim_social,
                tab_switches=val,
                completed_goals=3,
                total_goals=4,
                weights=(w1 / 100.0, w2 / 100.0, w3 / 100.0, w4 / 100.0),
            ).total_score
            for val in xs
        ]
        fig_line = px.line(
            pd.DataFrame({"Số lần rời tab": xs, "Focus Score": ys}),
            x="Số lần rời tab",
            y="Focus Score",
            markers=True,
            title="Đường cong suy giảm điểm số khi chuyển tab liên tục",
        )
        fig_line.update_yaxes(range=[0, 105])
        fig_line.update_layout(height=290, margin=dict(t=40, b=10, l=10, r=10))
        st.plotly_chart(fig_line, use_container_width=True)


def render_cloud_deploy_and_privacy_tab() -> None:
    """Render Tab 4: 3-Click Free Website Deployment Guide & Live PII Scrubber."""
    st.subheader("🌐 Đưa LifeAnalytics Lên Website Công Khai Miễn Phí (0 VNĐ — Giấu Kín OpenAI Key)")
    d1, d2 = st.columns(2)
    with d1:
        st.markdown("#### Cách 1: Streamlit Community Cloud (`share.streamlit.io` — Khuyên dùng, 2 phút)")
        st.markdown(
            "1. Đẩy mã nguồn lên GitHub (`https://github.com/hungdata/LifeAnalytics`).\n"
            "2. Đăng nhập `https://share.streamlit.io` → Nhấn **Create app**.\n"
            "3. Chọn Repo `hungdata/LifeAnalytics`, Branch `main`, Main file path: `dashboard/streamlit_app.py`.\n"
            "4. Mở **Advanced settings → Secrets**, dán biến môi trường phía server (không bao giờ lộ trên GitHub):"
        )
        st.code('OPENAI_API_KEY = "nhap-khoa-openai-cua-ban-tai-day"\nOPENAI_MODEL = "gpt-4o-mini"', language="toml")
    with d2:
        st.markdown("#### Cách 2: Render Cloud Blueprint (`render.yaml` — Full Web + FastAPI)")
        st.markdown(
            "1. Kho mã nguồn đã tích hợp sẵn file `render.yaml` ở thư mục gốc.\n"
            "2. Vào `https://dashboard.render.com` → **New → Blueprint** → Kết nối repo `LifeAnalytics`.\n"
            "3. Điền `OPENAI_API_KEY` vào ô biến môi trường bảo mật (`sync: false`) trên giao diện Render.\n"
            "4. Hệ thống tự động cấp tên miền HTTPS công khai `https://lifeanalytics-web.onrender.com`!"
        )

    st.divider()
    st.subheader("🛡️ Kiểm Thử Bộ Lọc Bảo Mật PII Trước Khi Gửi Lên OpenAI / Cloud DB")
    raw_sample = st.text_input(
        "Nhập thử URL bài học hoặc ghi chú có chứa email / OAuth token:",
        value="Ôn bài https://coursera.org/learn/nlp?access_token=mysecret999&module=3 cùng sv@hust.edu.vn",
    )
    st.markdown("**Chuỗi an toàn sau khi qua `sanitize_text()`:**")
    st.code(sanitize_text(raw_sample), language="text")


def main() -> None:
    st.set_page_config(
        page_title="LifeAnalytics Web — Understand Your Life Through Data",
        page_icon="🌐",
        layout="wide",
    )
    init_web_state()

    st.title("🌐 LifeAnalytics — Pure-Web Personal Data Intelligence & OpenAI Coach")
    st.caption(
        "100% Trực tuyến trên Trình duyệt · Không cần cài App Điện thoại hay Phần mềm Máy tính · Tích hợp OpenAI API"
    )

    server_key = resolve_server_openai_key()
    with st.sidebar:
        st.header("🔑 Cấu Hình OpenAI & Mục Tiêu")
        if server_key:
            st.success("🟢 OpenAI API: Đã cấu hình sẵn trên Server")
        else:
            st.info("⚪ Server chưa đặt sẵn `OPENAI_API_KEY` (có thể nhập tạm bên dưới)")

        user_key_input = st.text_input(
            "🔑 OpenAI API Key (gpt-4o-mini)",
            value="",
            type="password",
            help="Chỉ lưu trong RAM phiên trình duyệt hiện tại của bạn; không bao giờ ghi xuống mã nguồn.",
        ).strip()
        openai_model = st.selectbox(
            "Mô hình OpenAI",
            options=[DEFAULT_OPENAI_MODEL, "gpt-4o"],
            index=0,
        )
        daily_goal_hours = st.slider("Mục tiêu Học & Code mỗi ngày (giờ)", 1.0, 12.0, 4.0, 0.5)
        backend_url = st.text_input("FastAPI Cloud/Local URL (Tuỳ chọn)", value=DEFAULT_BACKEND_URL).rstrip("/")

        st.divider()
        st.caption(f"Số sự kiện Web trong phiên: **{len(st.session_state['web_events'])}**")

    effective_key = user_key_input or server_key

    t1, t2, t3, t4 = st.tabs(
        [
            "⏱️ Phòng Học Trực Tuyến (Web Focus Room)",
            "📊 Phân Tích Hành Vi & Cố Vấn OpenAI (AI Coach)",
            "🧮 Mô Phỏng Công Thức Focus Score (35/30/20/15)",
            "🌐 Deploy Lên Website Miễn Phí & Bảo Mật PII",
        ]
    )

    with t1:
        render_focus_room_and_sources_tab(
            effective_api_key=effective_key,
            openai_model=openai_model,
            backend_url=backend_url,
        )
    with t2:
        render_analytics_and_openai_tab(
            effective_api_key=effective_key,
            openai_model=openai_model,
            daily_goal_hours=daily_goal_hours,
        )
    with t3:
        render_focus_score_simulator_tab()
    with t4:
        render_cloud_deploy_and_privacy_tab()


if __name__ == "__main__":
    main()
