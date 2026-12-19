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
    assert "/health" in portal
    assert "http://127.0.0.1:8501" in portal
    assert "macOS, Windows" in portal
    assert "Mở bảng điều khiển chính" in portal
    assert "Kiểm tra trạng thái" in portal
    assert " — " not in portal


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
    assert "LifeAnalytics" in portal
    assert "Mở bảng điều khiển chính" in portal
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


def test_portal_and_focus_room_reflect_multi_os_macos_and_windows_support() -> None:
    rendered = build_focus_room_html(
        task_title="Phiên lập trình đa nền tảng",
        category="Coding",
        target_minutes=30,
        backend_url="http://127.0.0.1:8000",
    )
    assert "Khiên Hyper Focus 2 lớp" in rendered
    assert "macOS" in rendered
    assert "Windows" in rendered
    assert " — " not in rendered

    portal = build_deepwork_portal_html(streamlit_url="http://127.0.0.1:8501")
    assert "macOS, Windows và trình duyệt" in portal
    assert "Mở bảng điều khiển chính" in portal
    assert "/health" in portal
    assert " — " not in portal


def test_streamlit_windows_downloads_localization_and_adaptive_permissions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import requests
    import dashboard.streamlit_app as st_app

    assert st_app.MACOS_DOWNLOAD_URL.endswith("LifeAnalytics-macOS.zip")
    assert st_app.WINDOWS_DOWNLOAD_URL.endswith("LifeAnalytics-Windows.zip")
    assert st_app.EXTENSION_DOWNLOAD_URL.endswith("LifeAnalytics-Chrome-Extension.zip")
    assert st_app.vi_source("windows_native_app") == "Windows Native App"
    assert st_app.vi_source("macos_native_app") == "Menu Bar macOS"

    # OS detection & adaptive permission summary for Windows (via source or os_platform)
    assert st_app.detect_desktop_os_platform({"source": "windows_native_app"}, {}) == "windows"
    assert st_app.detect_desktop_os_platform({}, {"os_platform": "windows"}) == "windows"
    assert st_app.detect_desktop_os_platform({"source": "macos_native_app"}, {"os_platform": "darwin"}) == "macos"

    win_summary = st_app.build_desktop_permission_summary(
        {"source": "windows_native_app"},
        {"os_platform": "windows", "uia_available": True, "automation_status": "granted"},
    )
    assert win_summary["os_platform"] == "windows"
    assert "LifeAnalytics.exe" in win_summary["expander_title"]
    assert "Windows UI Automation" in win_summary["bullets_markdown"]
    assert "WASAPI" in win_summary["bullets_markdown"]
    assert win_summary["needs_attention"] is False

    win_fallback_summary = st_app.build_desktop_permission_summary(
        {"source": "windows_native_app"},
        {"uia_available": False, "automation_status": "denied"},
    )
    assert win_fallback_summary["needs_attention"] is True

    mac_summary = st_app.build_desktop_permission_summary(
        {"source": "macos_native_app"},
        {"os_platform": "macos", "ax_trusted": True, "automation_status": "granted"},
    )
    assert mac_summary["os_platform"] == "macos"
    assert "Accessibility" in mac_summary["bullets_markdown"]
    assert mac_summary["needs_attention"] is False

    # 1. Primary cross-platform endpoint `/api/v1/desktop/request-permissions` succeeds
    posted_calls: list[tuple[str, dict[str, object]]] = []

    class _Resp:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.ok = 200 <= status_code < 300

    def _post_desktop_ok(url: str, **kwargs: object) -> _Resp:
        body = dict(kwargs.get("json") or {})  # type: ignore[arg-type]
        posted_calls.append((url, body))
        return _Resp(200)

    monkeypatch.setattr(st_app._http, "post", _post_desktop_ok)
    assert st_app.trigger_desktop_permissions("http://127.0.0.1:8000", user_id="u_win", os_platform="windows") is True
    assert posted_calls == [
        (
            "http://127.0.0.1:8000/api/v1/desktop/request-permissions",
            {"user_id": "u_win", "os_platform": "windows", "open_settings_immediately": True},
        )
    ]

    # 2. Legacy backend returning 404 on `/api/v1/desktop/request-permissions` falls back to `/api/v1/macos/request-permissions`
    posted_calls.clear()

    def _post_with_legacy_fallback(url: str, **kwargs: object) -> _Resp:
        body = dict(kwargs.get("json") or {})  # type: ignore[arg-type]
        posted_calls.append((url, body))
        if url.endswith("/api/v1/desktop/request-permissions"):
            return _Resp(404)
        return _Resp(200)

    monkeypatch.setattr(st_app._http, "post", _post_with_legacy_fallback)
    assert st_app.trigger_desktop_permissions("http://127.0.0.1:8000", user_id="u_mac", os_platform="macos") is True
    assert [u for u, _ in posted_calls] == [
        "http://127.0.0.1:8000/api/v1/desktop/request-permissions",
        "http://127.0.0.1:8000/api/v1/macos/request-permissions",
    ]

    # 3. Network failure returns False cleanly without raising
    def _post_network_err(url: str, **kwargs: object) -> _Resp:
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(st_app._http, "post", _post_network_err)
    assert st_app.trigger_desktop_permissions("http://127.0.0.1:8000", user_id="u_err", os_platform="windows") is False


def test_intro_video_showcase_and_portal_embed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import dashboard.streamlit_app as st_app

    assert st_app.PROMO_VIDEO_PATH.is_file()
    assert st_app.PROMO_POSTER_PATH.is_file()
    assert not (st_app.DASHBOARD_ASSETS_DIR / "lifeanalytics_intro.mp4").exists()
    assert not (st_app.DASHBOARD_ASSETS_DIR / "lifeanalytics_intro_poster.jpg").exists()

    video_calls: list[tuple[str, str]] = []
    markdown_calls: list[str] = []

    class _DummyCtx:
        def __enter__(self) -> "_DummyCtx":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(st_app.st, "container", lambda **kwargs: _DummyCtx())
    monkeypatch.setattr(st_app.st, "columns", lambda spec, **kwargs: [_DummyCtx() for _ in spec])
    monkeypatch.setattr(st_app.st, "markdown", lambda body, **kwargs: markdown_calls.append(str(body)))
    monkeypatch.setattr(
        st_app.st,
        "video",
        lambda data, format="video/mp4", **kwargs: video_calls.append((str(data), format)),
    )

    assert st_app.render_intro_video_showcase(side_by_side=True, section_heading="Video giới thiệu ứng dụng") is True
    assert video_calls == [(str(st_app.PROMO_VIDEO_PATH), "video/mp4")]
    assert any("Video giới thiệu ứng dụng" in m for m in markdown_calls)

    # Graceful skip when promo video asset is missing
    monkeypatch.setattr(st_app, "PROMO_VIDEO_PATH", tmp_path / "missing_promo.mp4")
    assert st_app.render_intro_video_showcase() is False

    # Portal HTML includes escaped promo video & poster URLs without legacy switcher
    portal = build_deepwork_portal_html(
        streamlit_url="http://127.0.0.1:8501",
        promo_video_url='/assets/promo.mp4"onerror="alert(1)',
        promo_poster_url='/assets/promo.jpg"onload="alert(1)',
    )
    assert "<video" in portal
    assert '&quot;onerror=&quot;alert(1)' in portal
    assert '&quot;onload=&quot;alert(1)' in portal
    assert "Tổng quan 24 giây" not in portal
    assert " — " not in portal

