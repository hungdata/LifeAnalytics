"""Unit & integration tests for Stage 5 Behavioral Analytics, Adaptive Goal Pace & Evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from backend.app.main import app, repo
from evaluation.stage5_benchmark import run_full_stage5_benchmark
from ml_engine.analytics.behavioral_analytics import (
    aggregate_hourly_buckets_for_date,
    build_multiday_trend,
    compute_adaptive_goal_pace,
    compute_real_avg_session_min,
    extract_context_transitions,
)

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
client = TestClient(app)


def test_hour_boundary_splitting_conserves_duration_and_prevents_overflow() -> None:
    # 90-minute session from 09:50 to 11:20 local time -> 10m (09h), 60m (10h), 20m (11h)
    events = [
        {
            "start_time": "2026-12-20T09:50:00+07:00",
            "end_time": "2026-12-20T11:20:00+07:00",
            "duration_sec": 5400.0,
            "productivity_level": 2,
            "category": "Coding",
        }
    ]
    buckets = aggregate_hourly_buckets_for_date(
        events,
        target_date=datetime(2026, 12, 20, tzinfo=VN_TZ).date(),
        tz_name="Asia/Ho_Chi_Minh",
    )
    by_hr = {b["hour"]: b["focus_min"] for b in buckets}
    assert by_hr[9] == 10.0
    assert by_hr[10] == 60.0
    assert by_hr[11] == 20.0
    assert sum(by_hr.values()) == 90.0


def test_real_avg_session_min_ignores_distractions_and_never_floors_to_45() -> None:
    events = [
        {"duration_sec": 180.0, "productivity_level": 2},   # 3m
        {"duration_sec": 300.0, "productivity_level": 1},   # 5m
        {"duration_sec": 3600.0, "productivity_level": -2}, # 60m distraction (must be excluded)
    ]
    res = compute_real_avg_session_min(events)
    assert res["avg_session_min"] == 4.0
    assert res["longest_session_min"] == 5.0
    assert res["productive_session_count"] == 2


def test_adaptive_goal_pace_respects_night_owl_chronotype() -> None:
    # Build 5 days of historical night-owl study (21:00 - 23:00 local time)
    hist: list[dict[str, object]] = []
    base_day = datetime(2026, 12, 15, 21, 0, tzinfo=VN_TZ)
    for d in range(5):
        s_dt = base_day + timedelta(days=d)
        e_dt = s_dt + timedelta(hours=2)
        hist.append(
            {
                "start_time": s_dt.isoformat(),
                "end_time": e_dt.isoformat(),
                "duration_sec": 7200.0,
                "productivity_level": 2,
                "category": "Coding",
            }
        )

    # At 21:15 on day 6, night-owl has 0.5h done out of 4.0h goal -> shouldn't be flagged Tight pace
    now_night = datetime(2026, 12, 20, 21, 15, tzinfo=VN_TZ)
    pace = compute_adaptive_goal_pace(
        now_local=now_night,
        focus_work_hours=0.5,
        goal_hours=4.0,
        historical_events=hist,
        tz_name="Asia/Ho_Chi_Minh",
    )
    assert pace["goal_pace_message"] == "On pace"
    assert pace["goal_pace_detail"]["mode"] == "chronotype"
    assert pace["goal_pace_detail"]["chronotype_label"] == "Tối / Đêm"


def test_context_transitions_and_multiday_trend() -> None:
    t0 = datetime(2026, 12, 20, 10, 0, tzinfo=VN_TZ)
    events = [
        {
            "app_name": "Visual Studio Code",
            "title": "main.py",
            "category": "Coding",
            "productivity_level": 2,
            "start_time": t0.isoformat(),
            "end_time": (t0 + timedelta(minutes=20)).isoformat(),
            "duration_sec": 1200.0,
        },
        {
            "app_name": "Google Chrome",
            "domain": "facebook.com",
            "title": "Facebook",
            "category": "Social Media",
            "productivity_level": -2,
            "start_time": (t0 + timedelta(minutes=20, seconds=5)).isoformat(),
            "end_time": (t0 + timedelta(minutes=25, seconds=5)).isoformat(),
            "duration_sec": 300.0,
        },
        {
            "app_name": "Visual Studio Code",
            "title": "main.py",
            "category": "Coding",
            "productivity_level": 2,
            "start_time": (t0 + timedelta(minutes=25, seconds=15)).isoformat(),
            "end_time": (t0 + timedelta(minutes=55, seconds=15)).isoformat(),
            "duration_sec": 1800.0,
        },
    ]
    flow = extract_context_transitions(events, tz_name="Asia/Ho_Chi_Minh")
    assert flow["leak_count"] == 1
    assert flow["recovery_count"] == 1
    assert flow["transitions"][0]["source"] == "Visual Studio Code"
    assert flow["transitions"][0]["target"] == "facebook.com"
    assert flow["transitions"][0]["transition_type"] == "distraction_leak"

    trend = build_multiday_trend(events, end_date=t0.date(), days=7, goal_hours=4.0, tz_name="Asia/Ho_Chi_Minh")
    assert len(trend["daily_series"]) == 7
    assert trend["summary"]["active_days"] == 1


def test_backend_live_status_daily_and_trends_endpoints_stage5() -> None:
    repo.reset()
    now_local = datetime.now(VN_TZ).replace(minute=0, second=0, microsecond=0)
    today_str = now_local.date().isoformat()
    yesterday_local = now_local - timedelta(days=1)

    repo.events_by_key["s5_hist"] = {
        "idempotency_key": "s5_hist",
        "user_id": "stage5_user",
        "source": "windows_native_app",
        "app_name": "Visual Studio Code",
        "domain": "",
        "title": "main.py",
        "category": "Coding",
        "productivity_level": 2,
        "start_time": yesterday_local.isoformat(),
        "end_time": (yesterday_local + timedelta(minutes=40)).isoformat(),
        "duration_sec": 2400.0,
        "tab_switches": 1,
    }
    repo.events_by_key["s5_today_prod"] = {
        "idempotency_key": "s5_today_prod",
        "user_id": "stage5_user",
        "source": "windows_native_app",
        "app_name": "Visual Studio Code",
        "domain": "",
        "title": "streamlit_app.py",
        "category": "Coding",
        "productivity_level": 2,
        "start_time": (now_local - timedelta(minutes=20)).isoformat(),
        "end_time": (now_local - timedelta(minutes=15)).isoformat(),
        "duration_sec": 300.0,
        "tab_switches": 0,
    }
    repo.events_by_key["s5_today_dist"] = {
        "idempotency_key": "s5_today_dist",
        "user_id": "stage5_user",
        "source": "windows_native_app",
        "app_name": "Google Chrome",
        "domain": "tiktok.com",
        "title": "TikTok",
        "category": "Social Media",
        "productivity_level": -2,
        "start_time": (now_local - timedelta(minutes=14)).isoformat(),
        "end_time": (now_local - timedelta(minutes=4)).isoformat(),
        "duration_sec": 600.0,
        "tab_switches": 2,
    }

    live = client.get("/api/v1/live/status", params={"user_id": "stage5_user", "goal_hours": 4.0}).json()
    assert live["today"]["avg_session_min"] == 5.0
    assert "goal_pace_detail" in live["today"]
    assert len(live["today"]["context_transitions"]) == 1

    daily = client.get("/api/v1/analytics/daily", params={"user_id": "stage5_user", "date": today_str}).json()
    assert daily["avg_session_min"] == 5.0

    trends = client.get("/api/v1/analytics/trends", params={"user_id": "stage5_user", "days": 7}).json()
    assert len(trends["daily_series"]) == 7
    assert trends["leak_count"] == 1
    assert trends["chronotype_profile"]["active_days"] >= 1


def test_stage5_evaluation_benchmark_runs_cleanly() -> None:
    report = run_full_stage5_benchmark()
    clf = report["classifier_benchmark"]
    abl = report["pipeline_ablation"]
    ab = report["shield_ab_comparison"]

    assert 0.0 <= clf["macro_f1"] <= 1.0
    assert clf["accuracy"] >= 0.85
    assert abl["cross_hour_split_min"] == {"09h": 10.0, "10h": 60.0, "11h": 20.0}
    assert abl["split_hour_overflow_min"] == 0.0
    assert ab["delta"]["avg_session_min_diff"] > 0
