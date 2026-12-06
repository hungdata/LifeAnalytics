"""Unit tests for RescueTime 5-Level Taxonomy, Productivity Pulse, Focus Score & OpenAI Coach."""

from __future__ import annotations

from ml_engine.analytics.web_stats import build_7x24_study_heatmap, compute_peak_focus_window
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    OpenAIStudyCoach,
    classify_activity_rule_based,
    classify_rescuetime_activity,
    scrub_prompt_pii,
)
from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse


def test_rescuetime_5_level_classification_and_custom_overrides() -> None:
    ide = classify_rescuetime_activity(app_name="Visual Studio Code", title="main.py")
    assert ide["productivity_level"] == 2
    assert ide["category"] == "Coding"

    yt_lecture = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="youtube.com",
        title="MIT Linear Algebra Lecture 1",
    )
    assert yt_lecture["productivity_level"] == 2
    assert yt_lecture["category"] == "Education"

    la_dash = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="localhost:8501",
        title="LifeAnalytics Dashboard",
    )
    assert la_dash["productivity_level"] == 1

    blank_chrome = classify_rescuetime_activity(app_name="Google Chrome", domain="", title="New Tab")
    assert blank_chrome["productivity_level"] == 0

    zalo = classify_rescuetime_activity(app_name="Zalo", title="Chat")
    assert zalo["productivity_level"] == -1

    tiktok = classify_rescuetime_activity(domain="tiktok.com", title="For You")
    assert tiktok["productivity_level"] == -2

    chess_native = classify_rescuetime_activity(
        app_name="Chess",
        title="Game 1",
        app_category="public.app-category.board-games",
    )
    assert chess_native["productivity_level"] == -2
    assert chess_native["category"] == "Entertainment"

    chess_web = classify_rescuetime_activity(domain="chess.com", title="Play Chess Online")
    assert chess_web["productivity_level"] == -2

    overridden = classify_rescuetime_activity(
        domain="reddit.com",
        title="r/LocalLLaMA",
        custom_overrides={"reddit.com": {"productivity_level": 1, "category": "Education"}},
    )
    assert overridden["productivity_level"] == 1
    assert overridden["source"] == "user_override"

    legacy = classify_activity_rule_based("GitHub Pull Request: Optimize FastAPI SQL")
    assert legacy["productivity_level"] == 2


def test_productivity_pulse_math_and_5_level_breakdown() -> None:
    events = [
        {"duration_sec": 1800, "productivity_level": 2},   # 30m * 1.00 = 1800
        {"duration_sec": 600, "productivity_level": 1},    # 10m * 0.75 = 450
        {"duration_sec": 600, "productivity_level": -2},   # 10m * 0.00 = 0
    ]
    pulse = calculate_productivity_pulse(events)
    assert pulse["total_active_sec"] == 3000.0
    assert pulse["focus_work_sec"] == 2400.0
    assert pulse["distracting_sec"] == 600.0
    assert pulse["pulse_score"] == 75.0
    assert pulse["pulse_band"] == "Very Productive"


def test_prompt_pii_scrubber_and_focus_score_monotonicity() -> None:
    dirty = "Study https://example.com/auth?access_token=topsecret99&topic=ml user@school.edu.vn"
    clean = scrub_prompt_pii(dirty)
    assert "topsecret99" not in clean
    assert "user@school.edu.vn" not in clean

    high_focus = calculate_focus_score(5.0, 5.0, 50.0, 0.1, 1, 4, 4)
    low_focus = calculate_focus_score(5.0, 5.0, 15.0, 2.5, 25, 4, 4)
    assert high_focus.total_score > low_focus.total_score


def test_7x24_heatmap_and_offline_insight_fallback() -> None:
    unit_events = [
        {
            "start_ts": "2026-05-04T02:00:00Z",
            "duration_sec": 3000,
            "category": "Coding",
            "productivity_level": 2,
            "title": "unit_test_coding_block",
            "tab_switches": 2,
        }
    ]
    heatmap = build_7x24_study_heatmap(unit_events, tz_name="Asia/Ho_Chi_Minh")
    assert heatmap[0, 9] == 50.0
    assert compute_peak_focus_window(unit_events, tz_name="Asia/Ho_Chi_Minh") == "09:00 – 10:00"

    coach = OpenAIStudyCoach(api_key="")
    assert coach.is_configured is False
    ins = generate_non_causal_insights(
        metrics_summary={"study_hours": 0.83, "study_goal_hours": 4.0, "productivity_pulse": 85.0},
        focus_breakdown={"total_score": 78.0, "band_label": "Khá tốt"},
        sessions=unit_events,
        api_key="",
    )
    assert "Correlation" in ins["insight_markdown"]

    nudge_dist = coach.generate_live_nudge(
        current_activity={"app_name": "Google Chrome", "domain": "tiktok.com", "productivity_level": -2, "streak_sec": 30},
        today_summary={"productivity_pulse": 42.0, "focus_work_sec": 600, "distracting_sec": 900, "distraction_shifts_per_hour": 4.0},
        focustime={"is_active": False},
    )
    assert nudge_dist["recommended_action"] == "start_focustime"
    assert "tiktok.com" in nudge_dist["headline"]

    nudge_break = coach.generate_live_nudge(
        current_activity={"app_name": "Visual Studio Code", "domain": "", "productivity_level": 2, "streak_sec": 3300},
        today_summary={"productivity_pulse": 92.0, "focus_work_sec": 3300, "distracting_sec": 0},
        focustime={"is_active": True},
    )
    assert nudge_break["recommended_action"] == "take_break"


def test_classifier_safe_search_shield_and_plus2_false_positive_guards() -> None:
    # 1. Safe search domains with distractor search queries must NOT classify as -2
    for search_domain, title in (
        ("google.com", "facebook - Google Search"),
        ("www.google.com", "tiktok - Google Search"),
        ("google.com.vn", "instagram - Tìm trên Google"),
        ("duckduckgo.com", "facebook at DuckDuckGo"),
        ("bing.com", "reddit - Search"),
    ):
        res = classify_rescuetime_activity(
            app_name="Google Chrome",
            domain=search_domain,
            title=title,
        )
        assert res["productivity_level"] >= 0, f"Unexpected -2 for {search_domain}: {res}"

    # 2. deep-work-time.streamlit.app & focustime_blocked shield screen -> +1 Productivity
    shield = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="deep-work-time.streamlit.app",
        title="Đã giữ nhịp làm việc sâu trước facebook.com",
    )
    assert shield["productivity_level"] == 1
    assert shield["category"] == "Productivity"

    shield_param = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="",
        title="focustime_blocked=1&domain=facebook.com",
    )
    assert shield_param["productivity_level"] == 1
    assert shield_param["category"] == "Productivity"

    # 3. +2 productive domain with distractor repo/title stays +2 Coding
    gh_react = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="github.com",
        title="facebook/react",
    )
    assert gh_react["productivity_level"] == 2
    assert gh_react["category"] == "Coding"

    # 4. Real distractor domain and empty-domain distractor title remain -2
    fb_dom = classify_rescuetime_activity(domain="facebook.com", title="Home")
    assert fb_dom["productivity_level"] == -2
    assert fb_dom["category"] == "Social Media"

    fb_empty_dom = classify_rescuetime_activity(app_name="Google Chrome", domain="", title="Facebook")
    assert fb_empty_dom["productivity_level"] == -2
    assert fb_empty_dom["category"] == "Social Media"

    # 5. YouTube Shorts and generic YouTube remain -2
    yt_shorts = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="youtube.com",
        title="Funny clip #shorts",
    )
    assert yt_shorts["productivity_level"] == -2
    assert yt_shorts["category"] == "Entertainment"
