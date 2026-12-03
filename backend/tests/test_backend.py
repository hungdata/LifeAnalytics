"""Unit tests for LifeAnalytics RescueTime Live Heartbeat Merger, FocusTime & 12-Table Schema."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app, repo
from backend.app.privacy import sanitize_text, sanitize_url

client = TestClient(app)


def test_schema_sql_defines_all_12_tables_with_productivity_level() -> None:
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
    assert "productivity_level SMALLINT" in sql_text


def test_live_heartbeat_continuous_merger_focustime_blocker_and_rule_override() -> None:
    repo.reset()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=6)

    # 1. Blacklisted password vault is ignored immediately
    r_priv = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "desktop_agent",
            "app_name": "Keychain Access",
            "window_title": "Passwords",
            "idle_seconds": 0.5,
            "timestamp": t0.isoformat(),
        },
    )
    assert r_priv.json()["status"] == "ignored_privacy_blacklist"

    # 2. Continuous heartbeats in Visual Studio Code accumulate immediately (no 5m lag!)
    r1 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "desktop_agent",
            "app_name": "Visual Studio Code",
            "window_title": "main.py",
            "idle_seconds": 0.4,
            "timestamp": t0.isoformat(),
        },
    )
    assert r1.json()["status"] == "started_active"
    assert r1.json()["productivity_level"] == 2

    r2 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "desktop_agent",
            "app_name": "Visual Studio Code",
            "window_title": "main.py",
            "idle_seconds": 0.2,
            "timestamp": (t0 + timedelta(seconds=3)).isoformat(),
        },
    )
    assert r2.json()["status"] == "merged_active"
    assert r2.json()["streak_sec"] == 5.0  # initial 2s + 3s delta

    # 3. Start FocusTime -> visiting tiktok.com triggers `should_block=True`
    ft_start = client.post(
        "/api/v1/focustime/start",
        json={"user_id": "rt_tester", "target_minutes": 30},
    )
    assert ft_start.json()["is_active"] is True

    r_block = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "browser_extension",
            "app_name": "Google Chrome",
            "domain": "tiktok.com",
            "window_title": "TikTok Feed",
            "idle_seconds": 0.0,
            "timestamp": (t0 + timedelta(seconds=5)).isoformat(),
        },
    )
    assert r_block.json()["focustime"]["should_block"] is True

    status = client.get("/api/v1/live/status", params={"user_id": "rt_tester"}).json()
    assert status["current_activity"]["is_tracking"] is True
    assert status["today"]["total_active_sec"] >= 7.0
    assert status["today"]["context_switches"] == 1

    # 4. Custom rule override re-rates domain on the fly
    ov = client.post(
        "/api/v1/rules/override",
        json={"user_id": "rt_tester", "pattern": "tiktok.com", "productivity_level": 1, "category": "Productivity"},
    )
    assert ov.status_code == 200

    ft_stop = client.post("/api/v1/focustime/stop", json={"user_id": "rt_tester"})
    assert ft_stop.json()["is_active"] is False


def test_idempotent_batch_ingest_privacy_and_erasure() -> None:
    repo.reset()
    assert "xyz" not in sanitize_url("https://coursera.org/ml?access_token=xyz&w=1")
    assert "a@b.com" not in sanitize_text("Note a@b.com sk-proj1234567890abcdef")

    payload = {
        "events": [
            {
                "idempotency_key": "unit_test_idem_v3",
                "user_id": "u_batch",
                "source": "web_focus_room",
                "title": "FastAPI Architecture",
                "category": "Coding",
                "start_time": "2026-05-05T08:00:00Z",
                "end_time": "2026-05-05T09:00:00Z",
                "duration_sec": 3600,
                "tab_switches": 1,
            }
        ]
    }
    assert client.post("/api/v1/events/ingest", json=payload).json()["accepted"] == 1
    assert client.post("/api/v1/events/ingest", json=payload).json()["duplicates_skipped"] == 1
    assert (
        client.post(
            "/api/v1/privacy/erase-user-data",
            json={"user_id": "u_batch", "confirm_erasure": True},
        ).json()["deleted_events"]
        == 1
    )
