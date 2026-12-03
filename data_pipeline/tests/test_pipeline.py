"""Unit tests for LifeAnalytics Pure-Web Data Pipeline (Collectors, Idle Cleaner, Interval Merger)."""

from __future__ import annotations

from data_pipeline.cleaning.afk_cleaner import clean_web_events
from data_pipeline.collector.web_sources_client import (
    fetch_github_coding_events,
    normalize_web_focus_session,
    parse_calendar_ics,
    parse_study_csv,
)
from data_pipeline.fusion.interval_merger import build_focus_sessions, merge_web_intervals


def test_smart_browser_idle_subtraction_and_passive_reading_whitelist() -> None:
    """60m coding session with 20m browser-hidden idle -> 40m active; passive lecture preserved."""
    unit_test_interval_coding = {
        "event_uid": "unit_test_interval_1",
        "source": "web_focus_room",
        "start_ts": "2026-05-01T02:00:00Z",
        "end_ts": "2026-05-01T03:00:00Z",
        "duration_sec": 3600,
        "hidden_duration_sec": 1200,
        "category": "Coding",
        "title": "Build FastAPI Endpoint",
        "is_passive_reading": False,
    }
    unit_test_interval_lecture = {
        "event_uid": "unit_test_interval_2",
        "source": "web_focus_room",
        "start_ts": "2026-05-01T04:00:00Z",
        "end_ts": "2026-05-01T04:20:00Z",
        "duration_sec": 1200,
        "hidden_duration_sec": 900,
        "category": "Education",
        "title": "Coursera Distributed Systems Lecture PDF",
        "is_passive_reading": True,
    }

    cleaned = clean_web_events([unit_test_interval_coding, unit_test_interval_lecture])
    assert len(cleaned) == 2
    assert cleaned[0]["duration_sec"] == 2400.0  # 40 minutes
    assert cleaned[1]["duration_sec"] == 1200.0  # 20 minutes passive preserved
    assert cleaned[1]["is_passive_preserved"] is True


def test_deduplication_via_idempotency_key() -> None:
    ev = normalize_web_focus_session(
        {
            "task_title": "unit_test_interval_dedup",
            "category": "Education",
            "start_ts": "2026-05-01T08:00:00Z",
            "end_ts": "2026-05-01T08:30:00Z",
            "active_duration_sec": 1800,
        }
    )
    cleaned = clean_web_events([ev, dict(ev)])
    assert len(cleaned) == 1


def test_cross_source_sweep_line_union_prevents_double_counting() -> None:
    """60m Web Focus Room + 20m overlapping secondary Web/GitHub activity -> 60m union + 20m overlap."""
    focus_60m = {
        "event_uid": "unit_test_interval_focus",
        "source": "web_focus_room",
        "start_ts": "2026-05-01T09:00:00Z",
        "end_ts": "2026-05-01T10:00:00Z",
        "category": "Education",
        "title": "Linear Algebra Study",
    }
    social_20m = {
        "event_uid": "unit_test_interval_tab",
        "source": "csv_upload",
        "start_ts": "2026-05-01T09:20:00Z",
        "end_ts": "2026-05-01T09:40:00Z",
        "category": "Social Media",
        "title": "Browser Tab Distraction",
    }

    fused = merge_web_intervals([focus_60m, social_20m])
    assert fused["total_union_sec"] == 3600.0
    assert fused["total_raw_sec"] == 4800.0
    assert fused["overlap_sec"] == 1200.0
    assert any(item["is_multitasking_overlap"] for item in fused["annotated_events"])


def test_ics_and_csv_web_parsers_and_focus_session_builder() -> None:
    ics_sample = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:unit_test_ics_1\r\n"
        "DTSTART:20260502T010000Z\r\n"
        "DTEND:20260502T020000Z\r\n"
        "SUMMARY:Algorithms Seminar\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    ics_events = parse_calendar_ics(ics_sample)
    assert len(ics_events) == 1
    assert ics_events[0]["duration_sec"] == 3600.0

    csv_sample = "title,start_ts,duration_min,category,tab_switches\nSQL Indexing,2026-05-02T02:03:00Z,30,Coding,2\n"
    csv_events = parse_study_csv(csv_sample)
    assert len(csv_events) == 1
    assert csv_events[0]["tab_switches"] == 2

    sessions = build_focus_sessions(ics_events + csv_events, max_gap_sec=300)
    assert len(sessions) == 1
    assert sessions[0]["duration_sec"] == 5580.0  # 01:00 -> 02:33 = 93 mins


def test_github_collector_empty_username_returns_empty() -> None:
    assert fetch_github_coding_events("") == []
