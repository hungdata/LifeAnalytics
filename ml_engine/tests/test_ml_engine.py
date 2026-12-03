"""Unit tests for LifeAnalytics Pure-Web + OpenAI Intelligence Engine."""

from __future__ import annotations

from ml_engine.analytics.web_stats import build_7x24_study_heatmap, compute_peak_focus_window
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    OpenAIStudyCoach,
    classify_activity_rule_based,
    scrub_prompt_pii,
)
from ml_engine.scoring.focus_score import calculate_focus_score


def test_bilingual_rule_based_classifier_vietnamese_and_english() -> None:
    c1 = classify_activity_rule_based("GitHub Pull Request: Optimize FastAPI SQL")
    assert c1["category"] == "Coding"
    assert c1["confidence"] >= 0.85

    c2 = classify_activity_rule_based("Ôn thi Xác suất thống kê & Bài giảng Coursera")
    assert c2["category"] == "Education"

    c3 = classify_activity_rule_based("Lướt TikTok và Facebook")
    assert c3["category"] == "Social Media"


def test_prompt_pii_scrubber_strips_emails_and_tokens() -> None:
    dirty = "Study https://example.com/auth?access_token=topsecret99&topic=ml user@school.edu.vn"
    clean = scrub_prompt_pii(dirty)
    assert "topsecret99" not in clean
    assert "user@school.edu.vn" not in clean
    assert "topic=ml" in clean


def test_focus_score_bounds_and_monotonic_tab_switch_penalty() -> None:
    high_focus = calculate_focus_score(
        study_hours=5.0,
        study_goal_hours=5.0,
        avg_session_min=50.0,
        social_media_hours=0.2,
        tab_switches=1,
        completed_goals=4,
        total_goals=4,
    )
    fragmented = calculate_focus_score(
        study_hours=5.0,
        study_goal_hours=5.0,
        avg_session_min=15.0,
        social_media_hours=2.5,
        tab_switches=25,
        completed_goals=4,
        total_goals=4,
    )
    assert 0.0 <= high_focus.total_score <= 100.0
    assert 0.0 <= fragmented.total_score <= 100.0
    assert high_focus.total_score > fragmented.total_score
    assert high_focus.band_label == "Xuất sắc"


def test_7x24_web_study_heatmap_and_fallback_coach_without_api_key() -> None:
    unit_events = [
        {
            "start_ts": "2026-05-04T02:00:00Z",  # 09:00 Asia/Ho_Chi_Minh (Monday)
            "duration_sec": 3000,
            "category": "Coding",
            "title": "unit_test_coding_block",
            "tab_switches": 2,
        }
    ]
    heatmap = build_7x24_study_heatmap(unit_events, tz_name="Asia/Ho_Chi_Minh")
    assert heatmap.shape == (7, 24)
    assert heatmap[0, 9] == 50.0
    assert compute_peak_focus_window(unit_events, tz_name="Asia/Ho_Chi_Minh") == "09:00 – 10:00"

    coach = OpenAIStudyCoach(api_key="")
    assert coach.is_configured is False
    insight = generate_non_causal_insights(
        metrics_summary={"study_hours": 0.83, "study_goal_hours": 4.0, "tab_switches": 2, "peak_window": "09:00 – 10:00"},
        focus_breakdown={"total_score": 68.5, "band_label": "Trung bình"},
        sessions=unit_events,
        api_key="",
    )
    assert "Correlation" in insight["insight_markdown"]
