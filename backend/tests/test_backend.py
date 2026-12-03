"""Unit tests for LifeAnalytics Pure-Web + OpenAI Backend & 12-Table Cloud SQL Schema."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app, repo
from backend.app.privacy import sanitize_text, sanitize_url

client = TestClient(app)


def test_schema_sql_defines_all_12_pure_web_tables() -> None:
    schema_path = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"
    sql_text = schema_path.read_text(encoding="utf-8")
    expected_tables = {
        "users",
        "web_sessions_auth",
        "activity_categories",
        "raw_events",
        "activity_events",
        "classification_feedback",
        "focus_sessions",
        "tab_switch_logs",
        "daily_metrics",
        "weekly_metrics",
        "user_goals",
        "insights",
    }
    found = set(
        re.findall(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([a-zA-Z0-9_]+)", sql_text, re.IGNORECASE)
    )
    assert expected_tables.issubset(found)
    assert len(found) == 12


def test_web_privacy_scrubber_strips_tokens_emails_and_api_keys() -> None:
    clean_u = sanitize_url("https://coursera.org/learn/ml?access_token=xyz987&week=2")
    assert "xyz987" not in clean_u
    assert "week=2" in clean_u

    clean_t = sanitize_text("Notes by student@uni.edu.vn with sk-proj1234567890abcdef")
    assert "student@uni.edu.vn" not in clean_t
    assert "sk-proj1234567890abcdef" not in clean_t


def test_idempotent_web_ingestion_daily_analytics_ai_insights_and_erasure() -> None:
    repo.reset()
    payload = {
        "events": [
            {
                "idempotency_key": "unit_test_web_idem_01",
                "user_id": "unit_test_user",
                "source": "web_focus_room",
                "title": "FastAPI & Cloud SQL Study student@uni.edu.vn",
                "category": "Coding",
                "url": "https://docs.python.org/3/?token=secret123",
                "start_time": "2026-05-05T08:00:00Z",
                "end_time": "2026-05-05T09:00:00Z",
                "duration_sec": 3600,
                "tab_switches": 2,
            },
            {
                "idempotency_key": "unit_test_web_idem_02",
                "user_id": "unit_test_user",
                "source": "web_focus_room",
                "title": "1Password Vault Login",
                "category": "Personal",
                "url": "https://my.1password.com",
                "start_time": "2026-05-05T09:05:00Z",
                "end_time": "2026-05-05T09:10:00Z",
                "duration_sec": 300,
            },
        ]
    }
    r1 = client.post("/api/v1/events/ingest", json=payload)
    assert r1.status_code == 200
    assert r1.json() == {
        "accepted": 1,
        "duplicates_skipped": 0,
        "excluded_privacy_skipped": 1,
    }

    # Re-sending identical batch must skip duplicate via idempotency_key
    r2 = client.post("/api/v1/events/ingest", json=payload)
    assert r2.json()["accepted"] == 0
    assert r2.json()["duplicates_skipped"] == 1

    daily = client.get("/api/v1/analytics/daily", params={"user_id": "unit_test_user", "date": "2026-05-05"})
    assert daily.status_code == 200
    assert daily.json()["study_hours"] == 1.0

    ai_resp = client.post(
        "/api/v1/ai/insights",
        json={"user_id": "unit_test_user", "study_hours": 1.0, "study_goal_hours": 4.0, "tab_switches": 2},
    )
    assert ai_resp.status_code == 200
    assert "insight_markdown" in ai_resp.json()["insight"]

    erased = client.post(
        "/api/v1/privacy/erase-user-data",
        json={"user_id": "unit_test_user", "confirm_erasure": True},
    )
    assert erased.status_code == 200
    assert erased.json()["deleted_events"] == 1
