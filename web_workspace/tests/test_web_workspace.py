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


def test_deepwork_portal_uses_bright_palette() -> None:
    portal = build_deepwork_portal_html(streamlit_url="http://127.0.0.1:8501")
    assert "#F7FBFF" in portal
    assert "#1D63ED" in portal
    assert "/api/v1/live/status" in portal
    assert "http://127.0.0.1:8501" in portal
    assert "Chặn mạng xã hội" in portal
    assert "Chặn cả tin nhắn" in portal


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


def test_browser_extension_directory_removed() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert not (repo_root / "browser_extension").exists()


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
    assert '.stApp [data-testid="stMarkdownContainer"] a.dw-sanctuary-secondary' in css_payload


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


def test_focustime_shield_banner_renders_on_backend_timeout_with_safe_quay_ve_cta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import requests
    import dashboard.streamlit_app as st_app

    captured_html: list[str] = []
    captured_timeouts: list[float] = []

    class _DummyCol:
        def button(self, *args: object, **kwargs: object) -> bool:
            return False

    monkeypatch.setattr(st_app.st, "query_params", {"focustime_blocked": "1", "domain": "facebook.com"})
    monkeypatch.setattr(st_app.st, "markdown", lambda body, **kwargs: captured_html.append(str(body)))
    monkeypatch.setattr(st_app.st, "columns", lambda *args, **kwargs: [_DummyCol(), _DummyCol(), _DummyCol()])

    def _timeout_get(*args: object, **kwargs: object) -> object:
        captured_timeouts.append(float(kwargs.get("timeout", -1)))
        raise requests.Timeout("render cold start")

    monkeypatch.setattr(st_app._http, "get", _timeout_get)

    rendered = st_app.render_focustime_shield_banner_if_redirected("https://lifeanalytics-api.onrender.com")
    assert rendered is True
    assert captured_timeouts == [1.0]
    assert len(captured_html) == 1
    body = captured_html[0]
    assert "deep-work-time" in body
    assert "Hyper Focus đang bật" in body
    assert "facebook.com" in body
    assert '<a class="dw-sanctuary-cta" href="https://www.google.com" target="_blank" rel="noopener noreferrer">Quay về</a>' in body
    assert "target=\"_top\"" not in body


def test_focustime_shield_banner_sanitizes_empty_domain_and_unsafe_return_to(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dashboard.streamlit_app as st_app

    class _FakeResp:
        ok = True

        def json(self) -> dict[str, object]:
            return {
                "focustime": {"remaining_sec": 1200, "blocked_attempts": 3},
                "today": {"focus_work_sec": 3600},
            }

    class _DummyCol:
        def button(self, *args: object, **kwargs: object) -> bool:
            return False

    monkeypatch.setattr(st_app._http, "get", lambda *args, **kwargs: _FakeResp())
    monkeypatch.setattr(st_app.st, "columns", lambda *args, **kwargs: [_DummyCol(), _DummyCol(), _DummyCol()])

    # 1. Empty/whitespace domain + javascript: XSS return_to
    captured_html: list[str] = []
    monkeypatch.setattr(st_app.st, "markdown", lambda body, **kwargs: captured_html.append(str(body)))
    monkeypatch.setattr(
        st_app.st,
        "query_params",
        {"focustime_blocked": "1", "domain": "   ", "return_to": "javascript:alert(1)"},
    )
    assert st_app.render_focustime_shield_banner_if_redirected("http://127.0.0.1:8000") is True
    assert "trang gây xao nhãng" in captured_html[-1]
    assert 'href="https://www.google.com"' in captured_html[-1]
    assert "javascript:" not in captured_html[-1]

    # 2. Blocked domain return_to (facebook.com / tiktok.com) is rejected back to Google
    for bad_url in (
        "https://facebook.com",
        "https://m.facebook.com/feed",
        "https://www.tiktok.com/@trending",
        "data:text/html,<script>alert(1)</script>",
    ):
        monkeypatch.setattr(
            st_app.st,
            "query_params",
            {"focustime_blocked": "1", "domain": "", "return_to": bad_url},
        )
        assert st_app.render_focustime_shield_banner_if_redirected("http://127.0.0.1:8000") is True
        assert 'href="https://www.google.com"' in captured_html[-1]

    # 3. Safe return_to / safe_url is preserved and escaped
    monkeypatch.setattr(
        st_app.st,
        "query_params",
        {
            "focustime_blocked": "1",
            "domain": "facebook.com",
            "safe_url": 'https://www.google.com/search?q=python&oq="focus"',
        },
    )
    assert st_app.render_focustime_shield_banner_if_redirected("http://127.0.0.1:8000") is True
    assert 'href="https://www.google.com/search?q=python&amp;oq=&quot;focus&quot;"' in captured_html[-1]


def test_fetch_live_status_preserves_4s_default_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    import dashboard.streamlit_app as st_app

    seen_timeouts: list[float] = []

    class _OkResp:
        ok = True

        def json(self) -> dict[str, object]:
            return {"status": "ok"}

    def _fake_get(*args: object, **kwargs: object) -> _OkResp:
        seen_timeouts.append(float(kwargs.get("timeout", -1)))
        return _OkResp()

    monkeypatch.setattr(st_app._http, "get", _fake_get)
    res = st_app.fetch_live_status("http://127.0.0.1:8000", 4.0)
    assert res == {"status": "ok"}
    assert seen_timeouts == [4.0]
