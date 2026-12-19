"""Unit tests for the macOS & Windows 10/11 RescueTime Desktop Collector (22 macOS + 24 Windows Browsers)."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

import pytest
import requests

import desktop_agent
from desktop_agent.rescuetime_agent import (
    ALL_SUPPORTED_BROWSER_BUNDLE_IDS,
    DesktopSnapshot,
    collect_desktop_snapshot,
    parse_ioreg_idle_seconds,
    parse_lsappinfo_bundle_id,
    parse_lsappinfo_name,
    redirect_macos_browser_tab,
    run_agent_loop,
)
from desktop_agent.win32_telemetry import (
    ALL_WINDOWS_BROWSER_EXES,
    UIA_ButtonControlTypeId,
    UIA_ComboBoxControlTypeId,
    UIA_DocumentControlTypeId,
    UIA_EditControlTypeId,
    UIA_TabControlTypeId,
    UIA_TabItemControlTypeId,
    UIA_ToolBarControlTypeId,
    WINDOWS_CHROMIUM_BROWSERS,
    WINDOWS_GECKO_AND_OTHER_BROWSERS,
    _priority_walk_omnibox,
    _build_key_lparam,
    _is_address_bar_meta,
    _is_shield_nav_pending_or_loaded,
    _mark_pending_redirect,
    classify_windows_exe_category,
    clear_uia_address_cache,
    collect_windows_observation,
    compute_idle_seconds_from_ticks,
    infer_windows_browser_context_from_title,
    minimize_windows_window,
    normalize_omnibox_url,
    redirect_windows_browser_tab,
)


class _MockWin32Adapter:
    """Deterministic Win32/UIA/WASAPI/LockScreen test double for cross-OS verification."""

    def __init__(
        self,
        *,
        hwnd: int = 10100,
        window_title: str = "Visual Studio Code",
        pid: int = 4200,
        child_pids: list[int] | None = None,
        process_paths: dict[int, str] | None = None,
        version_meta: dict[str, tuple[str, str]] | None = None,
        registry_publishers: dict[str, str] | None = None,
        last_input_tick_ms: int = 100_000,
        tick_count64_ms: int = 104_500,
        locked: bool = False,
        audio_peak: float = 0.0,
        uia_available: bool = True,
        omnibox_url: str = "",
    ) -> None:
        self.hwnd = hwnd
        self.window_title = window_title
        self.pid = pid
        self.child_pids = list(child_pids or [])
        self.process_paths = dict(
            process_paths
            or {
                pid: r"C:\Users\dev\AppData\Local\Programs\Microsoft VS Code\Code.exe",
            }
        )
        self.version_meta = dict(version_meta or {})
        self.registry_publishers = dict(registry_publishers or {})
        self.last_input_tick_ms = last_input_tick_ms
        self.tick_count64_ms = tick_count64_ms
        self.locked = locked
        self.audio_peak = audio_peak
        self.uia_available = uia_available
        self.omnibox_url = omnibox_url
        self.address_bar_reads = 0
        self.redirect_calls: list[tuple[int, str, str]] = []
        self.minimized_hwnds: list[int] = []

    def get_foreground_window(self) -> int:
        return self.hwnd

    def get_window_text(self, hwnd: int) -> str:
        return self.window_title if hwnd == self.hwnd else ""

    def get_window_pid(self, hwnd: int) -> int:
        return self.pid if hwnd == self.hwnd else 0

    def enum_child_window_pids(self, _hwnd: int) -> list[int]:
        return list(self.child_pids)

    def get_process_image_path(self, pid: int) -> str:
        return self.process_paths.get(pid, "")

    def get_file_version_metadata(self, exe_path: str) -> tuple[str, str]:
        return self.version_meta.get(exe_path, ("", ""))

    def query_registry_publisher(self, exe_name: str, _exe_path: str = "") -> str:
        return self.registry_publishers.get(exe_name.lower(), "")

    def get_last_input_tick_ms(self) -> int:
        return self.last_input_tick_ms

    def get_tick_count64_ms(self) -> int:
        return self.tick_count64_ms

    def is_workstation_locked(self) -> bool:
        return self.locked

    def get_audio_peak_value(self) -> float:
        return self.audio_peak

    def is_uia_available(self) -> bool:
        return self.uia_available

    def read_browser_address_bar(
        self,
        _hwnd: int,
        _exe_name: str = "",
        _window_title: str = "",
    ) -> tuple[str, bool]:
        self.address_bar_reads += 1
        return self.omnibox_url, self.uia_available

    def redirect_browser_tab(self, hwnd: int, exe_name: str, shield_url: str) -> bool:
        self.redirect_calls.append((hwnd, exe_name, shield_url))
        self.omnibox_url = shield_url
        return True

    def minimize_window(self, hwnd: int) -> bool:
        if hwnd <= 0:
            return False
        self.minimized_hwnds.append(hwnd)
        return True


# =============================================================================
# macOS Regression Tests
# =============================================================================


def test_parse_ioreg_hid_idle_nanoseconds() -> None:
    sample_ioreg = '    | | |   "HIDIdleTime" = 2500000000\n'
    assert parse_ioreg_idle_seconds(sample_ioreg) == 2.5
    assert parse_ioreg_idle_seconds("no match here") == 0.0


def test_parse_lsappinfo_display_name_and_bundle_id_and_22_browsers() -> None:
    sample_ls = '"CFBundleIdentifier"="company.thebrowser.Browser"\n"LSDisplayName"="Arc"\n'
    assert parse_lsappinfo_name(sample_ls) == "Arc"
    assert parse_lsappinfo_bundle_id(sample_ls) == "company.thebrowser.Browser"
    assert len(ALL_SUPPORTED_BROWSER_BUNDLE_IDS) == 22


def test_collect_desktop_snapshot_returns_valid_real_structure() -> None:
    snap = collect_desktop_snapshot(enrich_browser=False)
    assert snap.source == "desktop_agent"
    assert isinstance(snap.app_name, str) and len(snap.app_name) > 0
    assert snap.idle_seconds >= 0.0
    assert isinstance(snap.os_platform, str) and len(snap.os_platform) > 0


def test_desktop_snapshot_positional_backwards_compatibility() -> None:
    snap = DesktopSnapshot(
        "desktop_agent",
        "Arc",
        "company.thebrowser.Browser",
        "github.com",
        "LifeAnalytics",
        "https://github.com/hungdata/LifeAnalytics",
        1.25,
        False,
        "2026-12-07T00:00:00+00:00",
    )
    assert snap.app_category == ""
    assert snap.os_platform == ""
    assert hasattr(desktop_agent, "collect_windows_observation")


def test_redirect_macos_browser_tab_url_and_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    recorded_cmds: list[list[str]] = []

    def _fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)

    # Unsupported bundle ID returns False without invoking osascript
    assert redirect_macos_browser_tab("com.apple.Chess", "Chess") is False
    assert recorded_cmds == []

    # Default URL uses deep-work-time.streamlit.app and checks focustime_blocked=1 guard
    monkeypatch.delenv("STREAMLIT_DASHBOARD_URL", raising=False)
    assert redirect_macos_browser_tab("com.google.Chrome", "facebook.com") is True
    assert len(recorded_cmds) == 1
    chrome_script = recorded_cmds[0][-1]
    assert "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com" in chrome_script
    assert 'if curU does not contain "focustime_blocked=1"' in chrome_script
    assert "active tab of front window" in chrome_script

    # STREAMLIT_DASHBOARD_URL env override and Safari WebKit syntax
    monkeypatch.setenv("STREAMLIT_DASHBOARD_URL", "https://custom-focus.example.com/")
    assert redirect_macos_browser_tab("com.apple.Safari", 'bad"domain.com') is True
    safari_script = recorded_cmds[1][-1]
    assert "https://custom-focus.example.com/?focustime_blocked=1&domain=bad%22domain.com" in safari_script
    assert 'if curU does not contain "focustime_blocked=1"' in safari_script
    assert "current tab of front window" in safari_script

    # Explicit dashboard_url parameter escapes quotes cleanly if present
    assert (
        redirect_macos_browser_tab(
            "com.google.Chrome",
            "tiktok.com",
            dashboard_url='https://example.com/?tag="test"',
        )
        is True
    )
    escaped_script = recorded_cmds[2][-1]
    assert r'\"test\"' in escaped_script


# =============================================================================
# Windows 10/11 Scale-Up Telemetry Tests (Contract A)
# =============================================================================


def test_windows_24_browsers_registry_and_uia_enrichment_with_cache() -> None:
    clear_uia_address_cache()
    assert len(WINDOWS_CHROMIUM_BROWSERS) == 16
    assert len(WINDOWS_GECKO_AND_OTHER_BROWSERS) == 8
    assert len(ALL_WINDOWS_BROWSER_EXES) == 24
    assert WINDOWS_CHROMIUM_BROWSERS.isdisjoint(WINDOWS_GECKO_AND_OTHER_BROWSERS)

    for idx, exe_name in enumerate(sorted(ALL_WINDOWS_BROWSER_EXES), start=1):
        pid = 5000 + idx
        exe_path = rf"C:\Program Files\Browsers\{exe_name}"
        adapter = _MockWin32Adapter(
            hwnd=20000 + idx,
            window_title="hungdata/LifeAnalytics - Pull Requests",
            pid=pid,
            process_paths={pid: exe_path},
            omnibox_url="www.github.com/hungdata/LifeAnalytics/pulls",
            uia_available=True,
        )
        obs1 = collect_windows_observation(enrich_browser=True, adapter=adapter)
        assert obs1.exe_name == exe_name
        assert obs1.domain == "github.com"
        assert obs1.url == "https://www.github.com/hungdata/LifeAnalytics/pulls"
        assert obs1.uia_available is True
        assert obs1.automation_status == "granted"
        assert obs1.app_category == ""
        assert adapter.address_bar_reads == 1

        # Second observation on same (hwnd, window_title) hits the cache without re-walking UIA
        obs2 = collect_windows_observation(enrich_browser=True, adapter=adapter)
        assert obs2.domain == "github.com"
        assert adapter.address_bar_reads == 1

        # Tab title change invalidates cache key and reads fresh omnibox URL
        adapter.window_title = "Docs · Python 3.12"
        adapter.omnibox_url = "https://docs.python.org/3/"
        obs3 = collect_windows_observation(enrich_browser=True, adapter=adapter)
        assert obs3.domain == "docs.python.org"
        assert obs3.url == "https://docs.python.org/3/"
        assert adapter.address_bar_reads == 2


def test_normalize_omnibox_url_cases() -> None:
    assert normalize_omnibox_url("github.com/hungdata/LifeAnalytics") == (
        "github.com",
        "https://github.com/hungdata/LifeAnalytics",
    )
    assert normalize_omnibox_url("www.wikipedia.org/wiki/Algorithms") == (
        "wikipedia.org",
        "https://www.wikipedia.org/wiki/Algorithms",
    )
    assert normalize_omnibox_url("localhost:8501/?focustime_blocked=1") == (
        "localhost",
        "http://localhost:8501/?focustime_blocked=1",
    )
    # Search phrases with spaces, single words, and browser internal schemes must be ignored
    assert normalize_omnibox_url("distributed consensus raft paper") == ("", "")
    assert normalize_omnibox_url("python") == ("", "")
    assert normalize_omnibox_url("chrome://settings/privacy") == ("", "")
    assert normalize_omnibox_url("edge://newtab") == ("", "")
    assert normalize_omnibox_url("about:blank") == ("", "")


def test_windows_browser_title_inference_edge_zwsp_and_exemptions() -> None:
    # Microsoft Edge zero-width space (\u200b) + multi-tab suffix + profile name
    edge_title = "Pull Request #42 · LifeAnalytics and 5 more pages - Personal - Microsoft\u200b Edge"
    clean_t, dom = infer_windows_browser_context_from_title(edge_title)
    assert clean_t == "Pull Request #42 · LifeAnalytics"
    assert dom == "github.com"

    # Vietnamese Edge multi-tab suffix
    vi_edge = "Tài liệu Cấu trúc dữ liệu và 3 trang khác - Cá nhân - Microsoft\u200b Edge"
    clean_vi, dom_vi = infer_windows_browser_context_from_title(vi_edge)
    assert clean_vi == "Tài liệu Cấu trúc dữ liệu"
    assert dom_vi == ""

    # Firefox em-dash suffix
    ff_title = "AsyncIO Event Loop — Stack Overflow — Mozilla Firefox"
    clean_ff, dom_ff = infer_windows_browser_context_from_title(ff_title)
    assert clean_ff == "AsyncIO Event Loop — Stack Overflow"
    assert dom_ff == "stackoverflow.com"

    # Safe-search exemptions: searching about social/video topics must NOT trigger distractor domains
    _, g_dom = infer_windows_browser_context_from_title(
        "facebook oauth2 pkce specification - Google Search - Google Chrome"
    )
    assert g_dom == "google.com"

    _, bing_dom = infer_windows_browser_context_from_title(
        "youtube data api quota - Search - Bing - Microsoft\u200b Edge"
    )
    assert bing_dom == "bing.com"

    _, ddg_dom = infer_windows_browser_context_from_title(
        "reddit distributed databases at DuckDuckGo — Zen Browser"
    )
    assert ddg_dom == "duckduckgo.com"

    # FocusTime Shield exemption: even when blocked domain name appears in shield banner title
    _, shield_dom = infer_windows_browser_context_from_title(
        "Đã giữ nhịp tập trung · chặn facebook.com · deep-work-time - Brave",
        dashboard_host="deep-work-time.streamlit.app",
    )
    assert shield_dom == "deep-work-time.streamlit.app"

    # Title fallback when UIA is unavailable in collect_windows_observation
    fallback_adapter = _MockWin32Adapter(
        hwnd=3333,
        window_title="LeetCode 75 Study Plan and 2 more pages - Work - Microsoft\u200b Edge",
        pid=6100,
        process_paths={6100: r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"},
        uia_available=False,
        omnibox_url="",
    )
    obs = collect_windows_observation(enrich_browser=True, adapter=fallback_adapter)
    assert obs.window_title == "LeetCode 75 Study Plan"
    assert obs.domain == "leetcode.com"
    assert obs.uia_available is False
    assert obs.automation_status == "title_fallback"


def test_uwp_application_frame_host_unwrapping() -> None:
    host_pid = 1200
    uwp_child_pid = 7840
    uwp_path = r"C:\Program Files\WindowsApps\4DF9E0F8.Netflix_7.0.0_x64\Netflix.exe"
    adapter = _MockWin32Adapter(
        hwnd=55000,
        window_title="Netflix",
        pid=host_pid,
        child_pids=[host_pid, uwp_child_pid],
        process_paths={
            host_pid: r"C:\Windows\System32\ApplicationFrameHost.exe",
            uwp_child_pid: uwp_path,
        },
        version_meta={uwp_path: ("Netflix", "Netflix, Inc.")},
    )
    obs = collect_windows_observation(enrich_browser=False, adapter=adapter)
    assert obs.pid == uwp_child_pid
    assert obs.exe_name == "netflix.exe"
    assert obs.exe_path == uwp_path
    assert obs.app_name == "Netflix"


def test_64bit_idle_rollover_and_lock_screen_afk_enforcement() -> None:
    # 32-bit LASTINPUTINFO.dwTime wraparound across 64-bit GetTickCount64 49.7-day boundary
    idle_rollover = compute_idle_seconds_from_ticks(
        last_input_tick_ms=0xFFFF_F0C0,
        current_tick64_ms=0x1_0000_1000,
    )
    assert idle_rollover == 8.0

    # 1. OpenInputDesktop workstation lock forces idle_seconds >= 120.0 even right after Win+L
    locked_adapter = _MockWin32Adapter(
        last_input_tick_ms=500_000,
        tick_count64_ms=502_000,  # 2.0s since Win+L keypress
        locked=True,
    )
    obs_locked = collect_windows_observation(enrich_browser=False, adapter=locked_adapter)
    assert obs_locked.is_locked is True
    assert obs_locked.idle_seconds == 120.0

    # 2. Foreground LockApp.exe / LogonUI.exe also enforces is_locked=True and preserves >120s idle
    for lock_exe, tick_now, expected_idle in (
        ("LockApp.exe", 510_000, 120.0),
        ("LogonUI.exe", 685_000, 185.0),
    ):
        lock_app_adapter = _MockWin32Adapter(
            pid=900,
            process_paths={900: rf"C:\Windows\SystemApps\{lock_exe}"},
            last_input_tick_ms=500_000,
            tick_count64_ms=tick_now,
            locked=False,
        )
        obs_la = collect_windows_observation(enrich_browser=False, adapter=lock_app_adapter)
        assert obs_la.is_locked is True
        assert obs_la.idle_seconds == expected_idle


def test_wasapi_audio_peak_threshold_and_headless_fallback() -> None:
    silent_obs = collect_windows_observation(
        enrich_browser=False,
        adapter=_MockWin32Adapter(audio_peak=0.0),
    )
    assert silent_obs.is_audible is False

    floor_obs = collect_windows_observation(
        enrich_browser=False,
        adapter=_MockWin32Adapter(audio_peak=0.0005),
    )
    assert floor_obs.is_audible is False

    playing_obs = collect_windows_observation(
        enrich_browser=False,
        adapter=_MockWin32Adapter(audio_peak=0.032),
    )
    assert playing_obs.is_audible is True


def test_classify_windows_exe_category_matrix() -> None:
    # Games: Steam, Epic, Riot, Battle.net, XboxGames, GOG, UE Win64-Shipping, and publisher hint
    assert (
        classify_windows_exe_category(
            "cs2.exe",
            r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike\cs2.exe",
        )
        == "windows.category.games"
    )
    assert classify_windows_exe_category("valorant-win64-shipping.exe") == "windows.category.games"
    assert classify_windows_exe_category("epicgameslauncher.exe") == "windows.category.games"
    assert classify_windows_exe_category("battle.net.exe") == "windows.category.games"
    assert (
        classify_windows_exe_category("forza.exe", r"D:\XboxGames\ForzaHorizon5\Content\forza.exe")
        == "windows.category.games"
    )
    assert (
        classify_windows_exe_category("witcher3.exe", r"C:\GOG Galaxy\Games\Witcher 3\witcher3.exe")
        == "windows.category.games"
    )
    assert (
        classify_windows_exe_category("customgame.exe", publisher="Riot Games, Inc.")
        == "windows.category.games"
    )

    # Developer tools: IDEs, terminals, shells, Docker, Postman, SSMS
    for dev_exe in (
        "Code.exe",
        "cursor.exe",
        "windsurf.exe",
        "devenv.exe",
        "pycharm64.exe",
        "idea64.exe",
        "WindowsTerminal.exe",
        "pwsh.exe",
        "powershell.exe",
        "wsl.exe",
        "Docker Desktop.exe",
        "Postman.exe",
        "Ssms.exe",
    ):
        assert classify_windows_exe_category(dev_exe) == "windows.category.developer"

    # Communication: Teams, Slack, Discord, Zalo, Telegram, Zoom
    for comm_exe in (
        "ms-teams.exe",
        "slack.exe",
        "discord.exe",
        "Zalo.exe",
        "Telegram.exe",
        "Zoom.exe",
    ):
        assert classify_windows_exe_category(comm_exe) == "windows.category.communication"

    # Productivity & Office: Word, Excel, PowerPoint, OneNote, Outlook, Notion, Obsidian
    for prod_exe in (
        "WINWORD.EXE",
        "EXCEL.EXE",
        "POWERPNT.EXE",
        "ONENOTE.EXE",
        "OUTLOOK.EXE",
        "Notion.exe",
        "Obsidian.exe",
    ):
        assert classify_windows_exe_category(prod_exe) == "windows.category.productivity"

    # Browsers stay uncategorized ("") so domain-level rules govern productivity scoring
    assert classify_windows_exe_category("msedge.exe", publisher="Microsoft Corporation") == ""
    assert classify_windows_exe_category("firefox.exe", publisher="Mozilla Corporation") == ""


def test_windows_browser_redirect_and_window_minimize(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LIFE_ANALYTICS_DASHBOARD_URL", raising=False)
    monkeypatch.delenv("STREAMLIT_DASHBOARD_URL", raising=False)

    adapter = _MockWin32Adapter(
        hwnd=7788,
        window_title="Facebook - Mozilla Firefox",
        pid=4411,
        process_paths={4411: r"C:\Program Files\Mozilla Firefox\firefox.exe"},
        omnibox_url="https://www.facebook.com/reel/123",
    )

    # Non-browser executable returns False without touching browser tabs
    assert redirect_windows_browser_tab("notepad.exe", "notepad", adapter=adapter) is False
    assert adapter.redirect_calls == []

    # First redirect navigates active Firefox tab to FocusTime Shield
    assert (
        redirect_windows_browser_tab("firefox.exe", "facebook.com", hwnd=7788, adapter=adapter)
        is True
    )
    assert len(adapter.redirect_calls) == 1
    assert adapter.redirect_calls[0] == (
        7788,
        "firefox.exe",
        "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com",
    )

    # Second redirect sees focustime_blocked=1 already active and avoids infinite loop
    assert (
        redirect_windows_browser_tab("firefox.exe", "facebook.com", hwnd=7788, adapter=adapter)
        is True
    )
    assert len(adapter.redirect_calls) == 1

    # Window minimization validates positive HWND
    assert minimize_windows_window(0, adapter=adapter) is False
    assert minimize_windows_window(7788, adapter=adapter) is True
    assert adapter.minimized_hwnds == [7788]


def test_collect_desktop_snapshot_and_agent_loop_on_win32(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_uia_address_cache()
    monkeypatch.setattr(sys, "platform", "win32")

    browser_adapter = _MockWin32Adapter(
        hwnd=8801,
        window_title="TikTok - Make Your Day - Brave",
        pid=5120,
        process_paths={5120: r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"},
        omnibox_url="https://www.tiktok.com/@ trending".replace(" ", ""),
        audio_peak=0.08,
        last_input_tick_ms=200_000,
        tick_count64_ms=203_500,
    )
    snap = collect_desktop_snapshot(enrich_browser=True, win32_adapter=browser_adapter)
    assert snap.os_platform == "windows"
    assert snap.bundle_id == "brave.exe"
    assert snap.app_name == "Brave"
    assert snap.domain == "tiktok.com"
    assert snap.is_audible is True
    assert snap.idle_seconds == 3.5

    class _FakeResp:
        ok = True

        @staticmethod
        def json() -> dict[str, Any]:
            return {"status": "ok", "focustime": {"is_active": True, "should_block": True}}

    posted_payloads: list[dict[str, Any]] = []

    def _fake_post(self_session: Any, url: str, json: dict[str, Any], timeout: float) -> _FakeResp:
        posted_payloads.append(json)
        return _FakeResp()

    monkeypatch.setattr(requests.Session, "post", _fake_post)

    # 1. FocusTime block on Windows browser triggers redirect_windows_browser_tab
    res_browser = run_agent_loop(
        backend_url="http://127.0.0.1:8000",
        user_id="win_test_user",
        once=True,
        api_key="la_dev_token123",
        win32_adapter=browser_adapter,
    )
    assert res_browser["backend_delivered"] is True
    assert posted_payloads[-1]["os_platform"] == "windows"
    assert len(browser_adapter.redirect_calls) == 1

    # 2. FocusTime block on native Windows game triggers minimize_windows_window
    game_adapter = _MockWin32Adapter(
        hwnd=9902,
        window_title="Counter-Strike 2",
        pid=6400,
        process_paths={
            6400: r"C:\Program Files (x86)\Steam\steamapps\common\Counter-Strike\cs2.exe"
        },
    )
    res_game = run_agent_loop(
        backend_url="http://127.0.0.1:8000",
        user_id="win_test_user",
        once=True,
        win32_adapter=game_adapter,
    )
    assert res_game["backend_delivered"] is True
    assert posted_payloads[-1]["app_category"] == "windows.category.games"
    assert game_adapter.minimized_hwnds == [9902]


def test_priority_walk_omnibox_finds_deep_chrome_url_and_releases_refs() -> None:
    class _Node:
        def __init__(
            self,
            node_id: str,
            ctrl_type: int,
            meta: str = "",
            value: str = "",
            children: list[_Node] | None = None,
        ) -> None:
            self.node_id = node_id
            self.ctrl_type = ctrl_type
            self.meta = meta
            self.value = value
            self.children = list(children or [])

    # Build a deep Chrome-like UIA tree (depth 10) with 45 tabs, 40 bookmarks,
    # a Document DOM trap, and a placeholder ComboBox wrapper before the real Edit.
    tabs = [
        _Node(
            f"tab_{i}",
            UIA_TabItemControlTypeId,
            meta=f"Tab {i}",
            children=[_Node(f"tab_close_{i}", UIA_ButtonControlTypeId, meta="Close")],
        )
        for i in range(45)
    ]
    bookmarks = [
        _Node(f"bm_{i}", UIA_ButtonControlTypeId, meta=f"Bookmark {i}") for i in range(40)
    ]
    dom_trap = _Node(
        "web_dom",
        UIA_DocumentControlTypeId,
        meta="YouTube",
        children=[
            _Node(
                "fake_dom_url",
                UIA_EditControlTypeId,
                meta="Address URL",
                value="https://evil.example/fake",
            )
        ],
    )
    real_edit = _Node(
        "real_omnibox",
        UIA_EditControlTypeId,
        meta="view_1012 Address and search bar OmniboxViewViews",
        value="youtube.com/watch?v=dQw4w9WgXcQ",
    )
    combo_wrapper = _Node(
        "combo_addr",
        UIA_ComboBoxControlTypeId,
        meta="Address and search bar",
        value="Search Google or type a URL",
        children=[real_edit],
    )
    # Place real_omnibox at depth 10 behind nested Chrome frame/layout panes
    toolbar_chain: _Node = _Node("loc_bar", 50033, meta="LocationBarView", children=[combo_wrapper])
    for lvl in range(6):
        toolbar_chain = _Node(f"pane_{lvl}", 50033, meta="Pane", children=[toolbar_chain])
    toolbar = _Node(
        "toolbar_view",
        UIA_ToolBarControlTypeId,
        meta="ToolbarView",
        children=[*bookmarks, toolbar_chain],
    )
    root = _Node(
        "root",
        50032,
        meta="Chrome_WidgetWin_1",
        children=[
            _Node("tab_strip", UIA_TabControlTypeId, meta="TabStrip", children=tabs),
            dom_trap,
            toolbar,
        ],
    )

    ref_counts: dict[str, int] = {}
    visited_dom_children: list[str] = []
    written: list[tuple[str, str]] = []

    def _get_children(node: _Node, max_siblings: int) -> list[_Node]:
        if node.node_id == "web_dom":
            visited_dom_children.append(node.node_id)
        out = node.children[:max_siblings]
        for child in out:
            ref_counts[child.node_id] = ref_counts.get(child.node_id, 0) + 1
        return out

    def _release(node: _Node) -> None:
        ref_counts[node.node_id] = ref_counts.get(node.node_id, 0) - 1

    # 1. Read mode resolves the real YouTube URL without touching Document DOM or leaking refs.
    found, wrote = _priority_walk_omnibox(
        root,
        get_control_type=lambda n: n.ctrl_type,
        get_meta=lambda n: n.meta,
        read_value=lambda n: n.value,
        get_children=_get_children,
        release=_release,
    )
    assert found == "youtube.com/watch?v=dQw4w9WgXcQ"
    assert wrote is False
    assert normalize_omnibox_url(found) == (
        "youtube.com",
        "https://youtube.com/watch?v=dQw4w9WgXcQ",
    )
    assert visited_dom_children == []
    assert all(count == 0 for count in ref_counts.values()), ref_counts

    # 2. Redirect mode targets the Edit input directly, skipping the ComboBox wrapper.
    ref_counts.clear()
    target_shield = "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=youtube.com"
    redir_val, redir_ok = _priority_walk_omnibox(
        root,
        get_control_type=lambda n: n.ctrl_type,
        get_meta=lambda n: n.meta,
        read_value=lambda n: n.value,
        write_value=lambda n, u: (written.append((n.node_id, u)) or True),
        get_children=_get_children,
        release=_release,
        set_new_url=target_shield,
    )
    assert redir_ok is True
    assert redir_val == target_shield
    assert written == [("real_omnibox", target_shield)]
    assert all(count == 0 for count in ref_counts.values()), ref_counts


def test_windows_facebook_redirect_stale_omnibox_retry_and_key_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_uia_address_cache()
    monkeypatch.delenv("LIFE_ANALYTICS_DASHBOARD_URL", raising=False)
    monkeypatch.delenv("STREAMLIT_DASHBOARD_URL", raising=False)

    # 1. Scan-code lParam layout for WM_KEYDOWN/WM_CHAR vs WM_KEYUP
    assert _build_key_lparam(0x1C, is_keyup=False) == 0x001C0001
    assert _build_key_lparam(0x1C, is_keyup=True) == 0xC01C0001

    # 2. Word-boundary URL matching avoids false hits on words like "hourly" / "curly"
    assert _is_address_bar_meta("hourly note input") is False
    assert _is_address_bar_meta("enter url") is True
    assert _is_address_bar_meta("thanh địa chỉ và tìm kiếm") is True
    assert _is_address_bar_meta("urlbar-input") is True

    # 3. Shield nav state differentiates stuck Facebook title vs loaded/pending Shield page
    shield_url = "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com"
    assert _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "LifeAnalytics - Google Chrome") is True
    assert _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "Streamlit - Google Chrome") is True
    assert _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "Đã giữ nhịp · facebook.com") is True
    assert _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "") is True
    assert (
        _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "Facebook - Google Chrome", now_mono=10.0)
        is False
    )
    _mark_pending_redirect(99, 1001, shield_url, attempt=1, now_mono=10.0)
    assert (
        _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "Facebook - Google Chrome", now_mono=12.5)
        is True
    )
    assert (
        _is_shield_nav_pending_or_loaded(99, 1001, shield_url, "Facebook - Google Chrome", now_mono=14.1)
        is False
    )

    # 4. End-to-end stale unsubmitted shield text recovery & attempt escalation
    class _RetryingAdapter(_MockWin32Adapter):
        def __init__(self) -> None:
            super().__init__(
                hwnd=8877,
                window_title="Facebook - Google Chrome",
                pid=5511,
                process_paths={5511: r"C:\Program Files\Google\Chrome\Application\chrome.exe"},
                omnibox_url="https://www.facebook.com/",
            )
            self.detailed_calls: list[tuple[int, str, str, bool, int]] = []

        def redirect_browser_tab(
            self,
            hwnd: int,
            exe_name: str,
            shield_url_arg: str,
            force_resubmit: bool = False,
            attempt: int = 1,
        ) -> bool:
            self.detailed_calls.append((hwnd, exe_name, shield_url_arg, force_resubmit, attempt))
            # Simulate SetValue leaving shield_url unsubmitted in the omnibox while title stays Facebook
            self.omnibox_url = shield_url_arg
            return True

    fake_now = [100.0]
    monkeypatch.setattr("desktop_agent.win32_telemetry.time.monotonic", lambda: fake_now[0])
    adapter = _RetryingAdapter()

    # Attempt 1 fires cleanly
    assert redirect_windows_browser_tab("chrome.exe", "facebook.com", hwnd=8877, adapter=adapter) is True
    assert len(adapter.detailed_calls) == 1
    assert adapter.detailed_calls[0][3:] == (False, 1)

    # Within 4.0s grace period: skip duplicate redirect and treat as pending navigation
    fake_now[0] = 102.0
    obs_pending = collect_windows_observation(enrich_browser=True, adapter=adapter)
    assert "focustime_blocked=1" in obs_pending.url
    assert redirect_windows_browser_tab("chrome.exe", "facebook.com", hwnd=8877, adapter=adapter) is True
    assert len(adapter.detailed_calls) == 1

    # After 4.0s if window title is still Facebook: re-detect facebook.com and escalate to attempt 2
    fake_now[0] = 104.5
    obs_stuck = collect_windows_observation(enrich_browser=True, adapter=adapter)
    assert obs_stuck.domain == "facebook.com"
    assert obs_stuck.url == ""
    assert redirect_windows_browser_tab("chrome.exe", "facebook.com", hwnd=8877, adapter=adapter) is True
    assert len(adapter.detailed_calls) == 2
    assert adapter.detailed_calls[1][3:] == (True, 2)

    # Once browser title changes to LifeAnalytics, stay settled forever even past grace window
    fake_now[0] = 120.0
    adapter.window_title = "LifeAnalytics - Google Chrome"
    obs_done = collect_windows_observation(enrich_browser=True, adapter=adapter)
    assert "focustime_blocked=1" in obs_done.url
    assert redirect_windows_browser_tab("chrome.exe", "facebook.com", hwnd=8877, adapter=adapter) is True
    assert len(adapter.detailed_calls) == 2

    # 5. _priority_walk_omnibox skip_if_shielded=False allows resubmitting stuck omnibox
    class _MiniNode:
        def __init__(self, ctrl_type: int, meta: str, value: str, children: list[_MiniNode] | None = None):
            self.ctrl_type = ctrl_type
            self.meta = meta
            self.value = value
            self.children = list(children or [])

    omnibox = _MiniNode(UIA_EditControlTypeId, "OmniboxViewViews", shield_url)
    root = _MiniNode(UIA_ToolBarControlTypeId, "ToolbarView", "", [omnibox])
    writes: list[str] = []

    val_skip, wrote_skip = _priority_walk_omnibox(
        root,
        get_control_type=lambda n: n.ctrl_type,
        get_meta=lambda n: n.meta,
        read_value=lambda n: n.value,
        write_value=lambda _n, u: (writes.append(u) or True),
        get_children=lambda n, m: n.children[:m],
        release=lambda _n: None,
        set_new_url=shield_url,
        skip_if_shielded=True,
    )
    assert val_skip == shield_url and wrote_skip is True and writes == []

    val_force, wrote_force = _priority_walk_omnibox(
        root,
        get_control_type=lambda n: n.ctrl_type,
        get_meta=lambda n: n.meta,
        read_value=lambda n: n.value,
        write_value=lambda _n, u: (writes.append(u) or True),
        get_children=lambda n, m: n.children[:m],
        release=lambda _n: None,
        set_new_url=shield_url,
        skip_if_shielded=False,
    )
    assert val_force == shield_url and wrote_force is True and writes == [shield_url]

    # 6. Verify returning to Facebook clears pending redirect state (fresh attempt=1)
    adapter.window_title = "Facebook - Google Chrome"
    adapter.omnibox_url = "https://www.facebook.com/watch"
    obs_back = collect_windows_observation(enrich_browser=True, adapter=adapter)
    assert obs_back.domain == "facebook.com"
    assert redirect_windows_browser_tab("chrome.exe", "facebook.com", hwnd=8877, adapter=adapter) is True
    assert len(adapter.detailed_calls) == 3
    assert adapter.detailed_calls[2][3:] == (False, 1)


