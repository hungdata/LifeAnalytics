"""Unit tests for LifeAnalytics Pure-Web Focus Workspace (`web_workspace/`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from web_workspace.focus_room import (
    build_deepwork_portal_html,
    build_focus_room_html,
    validate_focus_session_payload,
)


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


def test_deepwork_portal_and_extension_use_bright_palette_and_external_mv3_scripts() -> None:
    portal = build_deepwork_portal_html(streamlit_url="http://127.0.0.1:8501")
    assert "#F7FBFF" in portal
    assert "#1D63ED" in portal
    assert "/api/v1/live/status" in portal
    assert "http://127.0.0.1:8501" in portal

    repo_root = Path(__file__).resolve().parents[2]
    blocked_html = (repo_root / "browser_extension" / "blocked.html").read_text(encoding="utf-8")
    assert '<script src="blocked.js"></script>' in blocked_html
    assert (repo_root / "browser_extension" / "blocked.js").exists()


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


def test_focus_room_html_escapes_xss_and_clamps_extreme_durations() -> None:
    malicious = '</script><img src=x onerror=alert(1)> "Deep Work"'
    rendered = build_focus_room_html(
        task_title=malicious,
        category="NonExistentCategory",
        target_minutes=0,
        backend_url="http://127.0.0.1:8000/</script>",
    )
    assert "</script><img" not in rendered
    assert "<\\/script>" in rendered
    assert "&lt;/script&gt;" in rendered
    assert "01:00" in rendered
    assert "Học tập, 1 phút" in rendered
    assert " — " not in rendered

    clamped_high = build_focus_room_html(task_title="Ôn thi", target_minutes=999)
    assert "180:00" in clamped_high

    portal = build_deepwork_portal_html(streamlit_url='http://127.0.0.1:8501/"onload="alert(1)')
    assert "&quot;onload=&quot;" in portal
    assert "Điểm tập trung 0.0" in portal
    assert "Chặn mạng xã hội" in portal
    assert "Chặn cả tin nhắn" in portal
    assert "(-2 MXH)" not in portal
    assert "(-1, -2)" not in portal
    assert " — " not in portal

    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "   ", "active_duration_sec": 10})
    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "Valid", "hidden_duration_sec": -1})
    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "Valid", "tab_switches": -2})

    norm = validate_focus_session_payload(
        {"task_title": "A" * 260, "category": "UnknownCat", "active_duration_sec": 45.678}
    )
    assert len(norm["task_title"]) == 200
    assert norm["category"] == "Other"
    assert norm["active_duration_sec"] == 45.68


def test_browser_extension_mv3_csp_localization_and_2_level_controls() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    ext_dir = repo_root / "browser_extension"

    popup_html = (ext_dir / "popup.html").read_text(encoding="utf-8")
    popup_js = (ext_dir / "popup.js").read_text(encoding="utf-8")
    blocked_html = (ext_dir / "blocked.html").read_text(encoding="utf-8")
    blocked_js = (ext_dir / "blocked.js").read_text(encoding="utf-8")
    bg_js = (ext_dir / "background.js").read_text(encoding="utf-8")

    # Strict Manifest V3 CSP: external script tags only, zero inline JS or onclick attributes
    assert '<script src="popup.js"></script>' in popup_html
    assert "onclick=" not in popup_html
    assert "onclick=" not in blocked_html
    assert "prefers-reduced-motion: reduce" in popup_html
    assert "prefers-reduced-motion: reduce" in blocked_html

    # Vietnamese localization & 2-level Hyper Focus parity
    assert "PULSE_BAND_VI" in popup_js
    assert "CAT_VI" in popup_js
    assert "block_level: selectedBlockLevel" in popup_js
    assert " · " not in popup_js
    assert "(-2 MXH)" not in popup_html
    assert "(-1, -2)" not in popup_html
    assert " — " not in blocked_html
    assert "Chặn mạng xã hội" in popup_html
    assert "Chặn cả tin nhắn" in popup_html
    assert "Phiên bảo vệ đã hoàn tất" in blocked_js
    assert "LEVEL2_COMM_DOMAINS" in bg_js
    assert "chat.zalo.me" in bg_js
    assert "startGooglePairing" in popup_js
    assert "/api/v1/auth/pair-sessions/claim" in bg_js


def test_streamlit_css_injection_prevents_commonmark_html_block_split(monkeypatch: pytest.MonkeyPatch) -> None:
    import dashboard.streamlit_app as st_app

    captured: list[str] = []
    monkeypatch.setattr(st_app.st, "markdown", lambda body, **kwargs: captured.append(str(body)))

    st_app.inject_deepwork_studio_css()
    assert len(captured) == 1
    css_payload = captured[0]
    assert css_payload.startswith("<style>")
    assert css_payload.endswith("</style>")
    assert "\n\n" not in css_payload
    assert all(not line.startswith("    ") for line in css_payload.splitlines())
    # Guard against Streamlit Emotion h3 specificity overriding panel titles
    assert '.stApp [data-testid="stMarkdownContainer"] .dw-panel-title' in css_payload
    assert '.stApp [data-testid="stMarkdownContainer"] a.dw-sanctuary-cta' in css_payload


def test_focus_room_supports_bearer_tokens_for_multi_user_isolation() -> None:
    rendered = build_focus_room_html(
        task_title="Multi-User Test",
        category="Coding",
        target_minutes=25,
        backend_url="https://lifeanalytics-api.onrender.com",
        api_key="la_sess_test_token",
    )
    assert "Authorization" in rendered
    assert "la_sess_" in rendered
