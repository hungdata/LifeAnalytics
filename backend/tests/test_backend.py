"""Unit tests for RescueTime v4 REA Parity: 2-Level FocusTime, Daily Review Shifts & 12-Table DDL."""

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
    assert "macos_native_app" in sql_text


def test_live_heartbeat_2_level_focustime_and_daily_review_shifts() -> None:
    repo.reset()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=8)

    # 1. Start Strict Level-2 FocusTime (blocks both -2 Distractions AND -1 Comms)
    ft = client.post(
        "/api/v1/focustime/start",
        json={"user_id": "rt_tester", "target_minutes": 30, "block_level": 2},
    ).json()
    assert ft["is_active"] is True
    assert ft["block_level"] == 2

    # 2. Coding in VS Code (+2) -> not blocked
    r1 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Visual Studio Code",
            "window_title": "main.swift",
            "idle_seconds": 0.2,
            "timestamp": t0.isoformat(),
        },
    ).json()
    assert r1["focustime"]["should_block"] is False

    # 3. Shifting to Zalo (-1 Comm) under Level 2 -> triggers should_block & increments shifts!
    r2 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "chat.zalo.me",
            "window_title": "Zalo Web",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=4)).isoformat(),
        },
    ).json()
    assert r2["focustime"]["should_block"] is True

    status = client.get("/api/v1/live/status", params={"user_id": "rt_tester"}).json()
    assert status["today"]["distraction_shifts_per_hour"] > 0
    assert status["today"]["comm_shifts_per_hour"] > 0
    assert status["today"]["goal_pace_message"] in {"Goal met!", "On pace", "Tight pace"}

    # 4. 1-Click macOS Permission trigger sets pending_prompt & consumes it on next heartbeat
    trig = client.post(
        "/api/v1/macos/request-permissions",
        json={"user_id": "rt_tester", "open_settings_immediately": False},
    ).json()
    assert trig["status"] == "queued"

    r3 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "github.com",
            "window_title": "hungdata/LifeAnalytics",
            "idle_seconds": 0.1,
            "ax_trusted": True,
            "automation_status": "granted",
            "timestamp": (t0 + timedelta(seconds=6)).isoformat(),
        },
    ).json()
    assert r3["trigger_permission_prompt"] is True

    status_after = client.get("/api/v1/live/status", params={"user_id": "rt_tester"}).json()
    assert status_after["permissions"]["ax_trusted"] is True
    assert status_after["permissions"]["automation_status"] == "granted"
    assert status_after["permissions"]["pending_prompt"] is False
    assert "headline" in status_after["live_ai_suggestion"]
    assert "suggestion" in status_after["live_ai_suggestion"]

    refreshed = client.post(
        "/api/v1/ai/refresh-live-suggestion",
        json={"user_id": "rt_tester", "goal_hours": 4.0},
    ).json()
    assert refreshed["status"] == "refreshed"
    assert "headline" in refreshed["live_ai_suggestion"]

    # 5. Verify Facebook variants & YouTube Shorts trigger hard should_block under Standard Level 1
    client.post(
        "/api/v1/focustime/start",
        json={"user_id": "rt_tester", "target_minutes": 25, "block_level": 1},
    )
    for idx, fb_dom in enumerate(("facebook.com", "web.facebook.com", "m.facebook.com"), start=10):
        fb_hb = client.post(
            "/api/v1/live/heartbeat",
            json={
                "user_id": "rt_tester",
                "source": "macos_native_app",
                "app_name": "Google Chrome",
                "domain": fb_dom,
                "window_title": "Facebook",
                "url": f"https://{fb_dom}/",
                "idle_seconds": 0.1,
                "timestamp": (t0 + timedelta(seconds=idx)).isoformat(),
            },
        ).json()
        assert fb_hb["focustime"]["should_block"] is True

    rec = client.post(
        "/api/v1/focustime/record-block",
        json={"user_id": "rt_tester", "blocked_target": "facebook.com"},
    ).json()
    assert rec["focustime"]["blocked_attempts"] >= 4

    # 6. Verify macOS Chess.app (`public.app-category.board-games`), chess.com, and custom `/api/v1/focustime/blocklist`
    chess_app_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Chess",
            "app_category": "public.app-category.board-games",
            "window_title": "Human vs Computer",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=15)).isoformat(),
        },
    ).json()
    assert chess_app_hb["productivity_level"] == -2
    assert chess_app_hb["focustime"]["should_block"] is True

    chess_web_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "chess.com",
            "window_title": "Play Chess",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=17)).isoformat(),
        },
    ).json()
    assert chess_web_hb["focustime"]["should_block"] is True

    add_blk = client.post(
        "/api/v1/focustime/blocklist",
        json={"user_id": "rt_tester", "target_app_or_domain": "Music"},
    ).json()
    assert "Music" in add_blk["focustime"]["blocked_apps"]

    music_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Music",
            "window_title": "Playlist",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=19)).isoformat(),
        },
    ).json()
    assert music_hb["focustime"]["should_block"] is True

    client.post("/api/v1/focustime/stop", json={"user_id": "rt_tester"})


def test_idempotent_batch_ingest_privacy_and_erasure() -> None:
    repo.reset()
    assert "xyz" not in sanitize_url("https://coursera.org/ml?access_token=xyz&w=1")
    assert "a@b.com" not in sanitize_text("Note a@b.com sk-proj1234567890abcdef")

    payload = {
        "events": [
            {
                "idempotency_key": "unit_test_idem_v4",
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
