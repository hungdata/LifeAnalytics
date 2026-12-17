"""Unit tests for LifeAnalytics Pure-Web Focus Workspace (`web_workspace/`)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from web_workspace import jitai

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
    assert "document.hasFocus()" in rendered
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


# ---------------------------------------------------------------- GĐ 4: attention inference
_NODE_HARNESS = r"""
const vm = require('vm');
const els = {};
const mkEl = () => ({ textContent: '', style: {}, hidden: true, checked: false,
  classList: { toggle() {} }, getBoundingClientRect: () => ({ height: 200 }) });
const docL = {}, winL = {};
let nowMs = 1e12, focused = true, tick = null;
Date.now = () => nowMs;
globalThis.document = { hidden: false, body: {}, hasFocus: () => focused,
  getElementById: (id) => els[id] || (els[id] = mkEl()),
  querySelector: () => mkEl(),
  addEventListener: (ev, fn) => { docL[ev] = fn; } };
globalThis.window = { document, addEventListener: (ev, fn) => { winL[ev] = fn; },
  postMessage() {} };
window.top = window; window.parent = window;
globalThis.fetch = async () => ({ ok: true });
globalThis.setInterval = (fn) => { tick = fn; };
globalThis.setTimeout = () => {};
vm.runInThisContext(require('fs').readFileSync(process.argv[2], 'utf8'));

function advance(seconds, withInput) {
  for (let i = 0; i < seconds; i++) {
    nowMs += 1000;
    if (withInput) docL.pointermove();
    tick();
  }
}
const snap = () => vm.runInThisContext('({ activeSec, idleSec, blurSec, interruptions, bestStreakSec })');
const out = {};
startSession();
advance(30, true);                 // working with input
out.working = snap();
focused = false; advance(20, true); // other window in front (split screen)
out.blurred = snap();
focused = true; winL.focus();
advance(70, false);                // tab left open, nobody there
out.idle = snap();
els.passiveToggle.checked = true; docL.pointermove();
advance(300, false);               // passive reading until the confirmation shows
out.confirmShown = els.confirmBar.hidden === false;
markInput();                       // "still reading"
advance(1, false);
out.confirmed = snap();
advance(330, false);               // confirmation ignored
out.unanswered = snap();
console.log(JSON.stringify(out));
"""


def test_focus_room_counts_only_attended_time(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required to execute the Focus Room script")
    rendered = build_focus_room_html(task_title="Đọc giáo trình", target_minutes=60)
    script = re.search(r"<script>(.*)</script>", rendered, re.S).group(1)
    (tmp_path / "room.js").write_text(script, encoding="utf-8")
    (tmp_path / "harness.js").write_text(_NODE_HARNESS, encoding="utf-8")
    proc = subprocess.run(
        [node, str(tmp_path / "harness.js"), str(tmp_path / "room.js")],
        capture_output=True, text=True, encoding="utf-8", timeout=30, check=True,
    )
    out = json.loads(proc.stdout)

    assert out["working"]["activeSec"] == 30
    # Window lost focus while the tab stayed visible: the clock must stop (old code kept counting).
    assert out["blurred"]["activeSec"] == 30
    assert out["blurred"]["blurSec"] == 20
    # 70s without input: nothing of that stretch is credited as focus.
    assert out["idle"]["activeSec"] == 30
    assert out["idle"]["idleSec"] == 70
    assert out["idle"]["interruptions"] == 2
    assert out["idle"]["bestStreakSec"] == 30
    # Passive Reading: counted without input, then a confirmation is requested.
    assert out["confirmShown"] is True
    assert out["confirmed"]["activeSec"] == 30 + 301
    # Ignored confirmation: every second since the last confirmation is reclassified as idle.
    assert out["unanswered"]["activeSec"] == 30 + 300
    assert out["unanswered"]["idleSec"] == 70 + 331


def test_focus_room_sends_real_user_block_level_and_mode() -> None:
    rendered = build_focus_room_html(
        task_title="Học nhóm", user_id="viet_01", block_level=2, intervention_mode="jitai"
    )
    assert "user_id: 'local_user'" not in rendered
    assert 'const activeUserId = "viet_01";' in rendered
    assert "const activeBlockLevel = 2;" in rendered
    assert 'const interventionMode = "jitai";' in rendered

    norm = validate_focus_session_payload(
        {
            "task_title": "Học nhóm",
            "active_duration_sec": 600,
            "hidden_duration_sec": 100,
            "idle_duration_sec": 60,
            "blur_duration_sec": 40,
            "interruptions": 3,
        }
    )
    assert norm["attention_ratio"] == 0.75
    assert norm["interruptions"] == 3
    with pytest.raises(ValueError):
        validate_focus_session_payload({"task_title": "Bad", "idle_duration_sec": -1})


# ---------------------------------------------------------------- GĐ 4: JITAI friction policy
def test_jitai_friction_escalates_then_falls_back_to_hard_block() -> None:
    assert jitai.choose_friction("hard", 0)["tier"] == "hard"
    assert jitai.choose_friction("jitai", 0) == {"tier": "soft", "countdown_sec": 10, "passes_left": 2}
    assert jitai.choose_friction("jitai", 1)["countdown_sec"] == 20
    assert jitai.choose_friction("jitai", jitai.MAX_PASSES_PER_SESSION)["tier"] == "hard"

    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    ft = {"is_active": True, "intervention_mode": "jitai"}
    with pytest.raises(ValueError):
        jitai.grant_pass(ft, "facebook.com", "hi", now)
    with pytest.raises(ValueError):
        jitai.grant_pass(ft, "__all__", "mở hết mọi trang", now)  # snooze wildcard
    expires = jitai.grant_pass(ft, "facebook.com", "xem tin nhắn nhóm", now)
    assert expires == now + timedelta(seconds=120)
    jitai.grant_pass(ft, "zalo.me", "hỏi bạn đề bài", now)
    with pytest.raises(ValueError):
        jitai.grant_pass(ft, "tiktok.com", "một lý do nữa", now)

    assert "phút nữa" in jitai.nudge_message("facebook.com", 240, 1)
    assert "lần thứ 3" in jitai.nudge_message("facebook.com", 1200, 3)


def test_jitai_outcomes_compare_hard_and_soft_blocks() -> None:
    now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    sec = lambda n: now + timedelta(seconds=n)  # noqa: E731

    hard = {"is_active": True, "intervention_mode": "hard"}
    jitai.record_block(hard, "facebook.com", sec(0))
    jitai.record_block(hard, "facebook.com", sec(2))  # same visit, next heartbeat
    jitai.record_stop(hard, sec(20))  # gave up and switched the shield off

    soft = {"is_active": True, "intervention_mode": "jitai", "interventions": hard["interventions"]}
    jitai.record_block(soft, "facebook.com", sec(100))
    jitai.record_productive(soft, sec(110))  # went back to work
    jitai.record_productive(soft, sec(112))  # counted once per block
    jitai.record_block(soft, "tiktok.com", sec(200))
    jitai.grant_pass(soft, "tiktok.com", "xem clip thầy gửi", sec(215))
    jitai.record_block(soft, "facebook.com", sec(400))
    jitai.record_productive(soft, sec(400 + jitai.OUTCOME_WINDOW_SEC + 1))  # too late to attribute

    summary = jitai.summarize_outcomes(soft["interventions"])
    assert summary["hard"] == {
        "blocked": 1, "returned": 0, "pass": 0, "shield_off": 1,
        "returned_rate": 0.0, "pass_rate": 0.0, "shield_off_rate": 1.0,
    }
    assert summary["jitai"]["blocked"] == 3
    assert summary["jitai"]["returned"] == 1
    assert summary["jitai"]["pass"] == 1
    assert summary["jitai"]["shield_off"] == 0
    assert summary["jitai"]["returned_rate"] == 0.333
    assert jitai.outcome_lines(summary) == [
        "Chặn cứng: chặn 1 lần · quay lại làm việc 0% · xin mở tạm 0% · tắt khiên 100%",
        "Chặn mềm thích ứng: chặn 3 lần · quay lại làm việc 33% · xin mở tạm 33% · tắt khiên 0%",
    ]
    assert jitai.outcome_lines({}) == []


def test_exception_pass_api_unblocks_one_domain_for_two_minutes() -> None:
    from fastapi.testclient import TestClient

    from backend.app.main import app, repo

    repo.reset()
    client = TestClient(app)
    uid = "jitai_tester"
    t0 = datetime.now(timezone.utc)

    def heartbeat(domain: str, title: str, offset_sec: float, app_name: str = "Google Chrome") -> dict:
        return client.post(
            "/api/v1/live/heartbeat",
            json={
                "user_id": uid,
                "source": "macos_native_app",
                "app_name": app_name,
                "domain": domain,
                "window_title": title,
                "idle_seconds": 0.1,
                "timestamp": (t0 + timedelta(seconds=offset_sec)).isoformat(),
            },
        ).json()["focustime"]

    def ask_pass(domain: str, reason: str):
        return client.post(
            "/api/v1/focustime/exception", json={"user_id": uid, "domain": domain, "reason": reason}
        )

    def snooze(domain: str):
        return client.post("/api/v1/focustime/snooze", json={"user_id": uid, "target": domain})

    # Hard mode (default) has no reasoned pass; its plain snooze is logged for the comparison.
    client.post("/api/v1/focustime/start", json={"user_id": uid, "target_minutes": 30})
    assert ask_pass("facebook.com", "xem tin nhắn nhóm").status_code == 409
    assert snooze("reddit.com").json()["focustime"]["intervention_summary"]["hard"]["pass"] == 1

    started = client.post(
        "/api/v1/focustime/start",
        json={"user_id": uid, "target_minutes": 30, "intervention_mode": "jitai"},
    ).json()
    assert started["friction_tier"] == "soft"
    assert started["countdown_sec"] == 10

    blocked = heartbeat("facebook.com", "Facebook", 1)
    assert blocked["should_block"] is True
    assert blocked["block_episodes"] == 1

    assert ask_pass("facebook.com", "hi").status_code == 409  # reason too short
    assert snooze("facebook.com").status_code == 409  # JITAI cannot be bypassed without a reason
    granted = ask_pass("www.Facebook.com", "xem tin nhắn nhóm").json()
    assert granted["status"] == "granted"
    assert granted["focustime"]["snoozed_targets"]["facebook.com"] == 120
    assert granted["focustime"]["countdown_sec"] == 20  # next pass costs more waiting

    assert heartbeat("facebook.com", "Facebook", 5)["should_block"] is False
    assert heartbeat("tiktok.com", "TikTok", 40)["should_block"] is True  # pass covers one domain
    after_expiry = heartbeat("facebook.com", "Facebook", 200)
    assert after_expiry["should_block"] is True
    assert "facebook.com" not in after_expiry["snoozed_targets"]

    client.post("/api/v1/focustime/stop", json={"user_id": uid})
    status = client.get("/api/v1/live/status", params={"user_id": uid}).json()["focustime"]
    assert status["intervention_summary"]["jitai"]["pass"] == 1
    assert status["intervention_summary"]["jitai"]["shield_off"] == 1
    repo.reset()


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


def test_shield_page_grants_passes_to_the_signed_in_account(monkeypatch: pytest.MonkeyPatch) -> None:
    import dashboard.streamlit_app as st_app

    class _Col:
        def button(self, *args: object, **kwargs: object) -> bool:
            return False

    seen: dict[str, object] = {}

    def _status(_url: str, _goal: float, user_id: str = "local_user", timeout: float = 4.0) -> dict:
        seen["status_user"] = user_id
        return {"focustime": {"is_active": True, "intervention_mode": "jitai", "friction_tier": "soft"}}

    def _gate(_url: str, domain: str, _ft: object, user_id: str) -> None:
        seen.update(gate_user=user_id, domain=domain)

    monkeypatch.setattr(st_app, "fetch_live_status", _status)
    monkeypatch.setattr(st_app, "render_jitai_soft_gate", _gate)
    monkeypatch.setattr(st_app, "render_html", lambda *_a: None)
    monkeypatch.setattr(st_app.st, "columns", lambda *_a, **_k: [_Col(), _Col(), _Col()])
    monkeypatch.setattr(st_app.st, "query_params", {"focustime_blocked": "1", "domain": "facebook.com"})
    monkeypatch.setattr(st_app._http, "headers", {})

    assert st_app.render_focustime_shield_banner_if_redirected("http://127.0.0.1:8000") is True
    assert seen == {"status_user": "local_user", "gate_user": "local_user", "domain": "facebook.com"}

    monkeypatch.setattr(st_app, "is_google_logged_in", lambda: True)
    monkeypatch.setattr(
        st_app, "exchange_google_session", lambda *_a: {"user_id": "g_viet", "session_token": "la_sess_x"}
    )
    assert st_app.render_focustime_shield_banner_if_redirected("http://127.0.0.1:8000", admin_key="k") is True
    assert seen["status_user"] == seen["gate_user"] == "g_viet"
    assert st_app._http.headers == {"Authorization": "Bearer la_sess_x"}
