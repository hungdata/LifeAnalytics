"""Unit tests for LifeAnalytics Pure-Web Focus Workspace (`web_workspace/`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from web_workspace.focus_room import build_focus_room_html, validate_focus_session_payload


def test_focus_room_html_embeds_page_visibility_and_blur_hooks() -> None:
    rendered = build_focus_room_html(
        task_title="Thiết kế CSDL Cloud PostgreSQL",
        category="Coding",
        target_minutes=45,
        backend_url="http://localhost:8000",
    )
    assert "visibilitychange" in rendered
    assert "window.addEventListener('blur'" in rendered
    assert "window.addEventListener('focus'" in rendered
    assert "45:00" in rendered
    assert "Thiết kế CSDL Cloud PostgreSQL" in rendered
    assert "/api/v1/focustime/start" in rendered


def test_validate_focus_session_payload_enforces_non_negative_metrics() -> None:
    valid = validate_focus_session_payload(
        {
            "task_title": "unit_test_web_session",
            "category": "Education",
            "active_duration_sec": 1500,
            "hidden_duration_sec": 60,
            "tab_switches": 2,
        }
    )
    assert valid["source"] == "web_focus_room"
    assert valid["active_duration_sec"] == 1500.0
    assert valid["tab_switches"] == 2

    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "", "active_duration_sec": 100})

    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "Bad", "active_duration_sec": -5})


def test_legacy_desktop_and_mobile_clients_directory_removed() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert not (repo_root / "clients").exists()
