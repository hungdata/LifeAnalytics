"""
Comprehensive unit & Contract C integration tests for the Windows 10/11 Native System Tray
application (`windows_app/`). Runs 100% deterministically on macOS, Linux, and Windows.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from windows_app.agent_vm import (
    NativeWindowsObservation,
    WindowsAgentViewModel,
    parse_lifeanalytics_deep_link,
)
from windows_app.config import (
    InMemoryConfigRegistrySync,
    WindowsAppConfig,
    is_safe_http_endpoint,
)
from windows_app.generate_icon import WINDOWS_ICO_SIZES, generate_windows_ico
from windows_app.hyperfocus import (
    ALL_WINDOWS_BROWSER_EXES,
    WINDOWS_CHROMIUM_BROWSERS,
    WINDOWS_GECKO_AND_OTHER_BROWSERS,
    GraceCooldownGate,
    WindowsHyperFocusRules,
    infer_windows_browser_context_from_title,
)
from windows_app.registry_and_startup import (
    PROTOCOL_COMMAND_KEY,
    PROTOCOL_ROOT_KEY,
    RUN_AUTOSTART_KEY,
    RUN_VALUE_NAME,
    InMemoryRegistryBackend,
    SingleInstanceDeepLinkServer,
    activate_running_instance,
    build_scheduled_task_xml,
    disable_autostart,
    enable_autostart,
    is_autostart_enabled,
    is_uri_protocol_registered,
    ping_running_instance,
    register_uri_protocol,
    send_deep_link_to_running_instance,
    unregister_uri_protocol,
)
from windows_app.tray_and_ui import (
    POPOVER_WIDTH,
    SHIELD_HEIGHT,
    SHIELD_WIDTH,
    ScreenBounds,
    WindowsTrayApplication,
    compute_popover_anchor_rect,
    detect_taskbar_edge,
    verify_windows_shield_self_test,
)

WINDOWS_APP_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = WINDOWS_APP_DIR.parent


def _make_obs(
    app_name: str = "Visual Studio Code",
    exe_name: str = "code.exe",
    domain: str = "",
    window_title: str = "main.py - Life_analysis - Visual Studio Code",
    url: str = "",
    app_category: str = "windows.category.developer",
    hwnd: int = 501,
    idle_seconds: float = 0.0,
    is_locked: bool = False,
    uia_available: bool = True,
) -> NativeWindowsObservation:
    return NativeWindowsObservation(
        source="windows_native_app",
        os_platform="windows",
        supported_browsers_count=24,
        hwnd=hwnd,
        pid=4100,
        app_name=app_name,
        app_category=app_category,
        exe_name=exe_name,
        exe_path=f"C:\\Program Files\\{app_name}\\{exe_name}",
        bundle_id="io.hungdata.LifeAnalytics" if exe_name == "lifeanalytics.exe" else exe_name,
        domain=domain,
        window_title=window_title,
        url=url,
        idle_seconds=idle_seconds,
        is_audible=False,
        is_locked=is_locked,
        uia_available=uia_available,
        ax_trusted=uia_available,
        automation_status="granted" if uia_available else "fallback_title_only",
        timestamp="2026-12-07T14:00:00+00:00",
    )


# ==============================================================================
# 1. Config, Atomic JSON Persistence & HKCU Sync Tests
# ==============================================================================


def test_config_atomic_json_hkcu_sync_and_env_overrides(tmp_path: Path) -> None:
    appdata = tmp_path / "Roaming"
    reg_sync = InMemoryConfigRegistrySync()
    cfg = WindowsAppConfig(
        env={"APPDATA": str(appdata)},
        registry_sync=reg_sync,
    )
    assert cfg.config_dir == appdata / "LifeAnalytics"
    assert not cfg.is_paired
    assert cfg.backend_url == "https://lifeanalytics-api.onrender.com"
    assert cfg.dashboard_url == "https://deep-work-time.streamlit.app"

    cfg.update(
        backend_url="https://api.example.org///",
        dashboard_url="https://dash.example.org/",
        device_token="la_dev_win_real_tok_01",
        user_id="usr_win_01",
        focus_minutes=50,
        focus_block_level=2,
    )
    assert cfg.config_path.exists()
    assert cfg.backend_url == "https://api.example.org"
    assert cfg.dashboard_host == "dash.example.org"
    assert cfg.is_paired is True
    assert cfg.auth_headers() == {"Authorization": "Bearer la_dev_win_real_tok_01"}

    # Simulate deleted config.json recovering cleanly from HKCU\Software\LifeAnalytics
    cfg.config_path.unlink()
    recovered = WindowsAppConfig(
        env={"APPDATA": str(appdata)},
        registry_sync=reg_sync,
    )
    assert recovered.device_token == "la_dev_win_real_tok_01"
    assert recovered.focus_minutes == 50
    assert recovered.focus_block_level == 2

    # LIFE_ANALYTICS_* environment variables override persisted settings
    overridden = WindowsAppConfig(
        env={
            "APPDATA": str(appdata),
            "LIFE_ANALYTICS_BACKEND_URL": "http://127.0.0.1:8000/",
            "LIFE_ANALYTICS_API_KEY": "admin_bff_secret",
            "LIFE_ANALYTICS_DEVICE_TOKEN": "",
            "LIFE_ANALYTICS_FOCUS_MINUTES": "15",
        },
        registry_sync=reg_sync,
    )
    overridden.update(device_token="", api_key="")
    assert overridden.backend_url == "http://127.0.0.1:8000"
    assert overridden.api_key == "admin_bff_secret"
    assert overridden.auth_headers() == {"X-API-Key": "admin_bff_secret"}
    assert overridden.focus_minutes == 15

    assert is_safe_http_endpoint("https://lifeanalytics-api.onrender.com") is True
    assert is_safe_http_endpoint("http://127.0.0.1:8000") is True
    assert is_safe_http_endpoint("http://evil-remote.example.com") is False
    assert is_safe_http_endpoint("javascript:alert(1)") is False
    assert is_safe_http_endpoint("file:///C:/Windows/System32/calc.exe") is False


# ==============================================================================
# 2. HKCU URI Scheme, Autostart, Scheduled Task XML & Single-Instance IPC Tests
# ==============================================================================


def test_registry_uri_protocol_autostart_and_scheduled_task_xml() -> None:
    reg = InMemoryRegistryBackend()
    exe = r"C:\Users\Student\AppData\Local\Programs\LifeAnalytics\LifeAnalytics.exe"
    icon = r"C:\Users\Student\AppData\Local\Programs\LifeAnalytics\AppIcon.ico"

    info = register_uri_protocol(exe_path=exe, icon_path=icon, registry=reg)
    assert info["scheme"] == "lifeanalytics"
    assert is_uri_protocol_registered(registry=reg) is True
    assert reg.get_value(PROTOCOL_ROOT_KEY, "URL Protocol") == ""
    cmd_val = reg.get_value(PROTOCOL_COMMAND_KEY, "")
    assert isinstance(cmd_val, str) and '--pair-url "%1"' in cmd_val

    auto_info = enable_autostart(exe_path=exe, registry=reg)
    assert auto_info["status"] == "enabled"
    assert is_autostart_enabled(registry=reg) is True
    assert exe in str(reg.get_value(RUN_AUTOSTART_KEY, RUN_VALUE_NAME))

    disable_autostart(registry=reg)
    assert is_autostart_enabled(registry=reg) is False

    unregister_uri_protocol(registry=reg)
    assert is_uri_protocol_registered(registry=reg) is False

    xml_doc = build_scheduled_task_xml(
        exe_path=exe,
        user_id=r"DESKTOP-WIN11\Student&Dev",
        description="LifeAnalytics <Tray & Hyper-Focus>",
    )
    assert "<RunLevel>LeastPrivilege</RunLevel>" in xml_doc
    assert "<MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>" in xml_doc
    assert "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>" in xml_doc
    # Strip UTF-16 declaration line so ElementTree parses the Python str XML cleanly
    xml_body = "\n".join(xml_doc.splitlines()[1:])
    parsed = ET.fromstring(xml_body)
    assert parsed.tag.endswith("Task")


def test_single_instance_localhost_deep_link_ipc(tmp_path: Path) -> None:
    received_urls: list[str] = []
    activated_count = [0]

    server = SingleInstanceDeepLinkServer(
        on_deep_link=received_urls.append,
        config_dir=tmp_path,
        on_activate=lambda: activated_count.__setitem__(0, activated_count[0] + 1),
    )
    assert server.start() is True
    try:
        assert ping_running_instance(config_dir=tmp_path) is True
        # A second server in the same config_dir must detect the primary instance and decline to bind
        second = SingleInstanceDeepLinkServer(on_deep_link=lambda _u: None, config_dir=tmp_path)
        assert second.start() is False

        cb_url = "lifeanalytics://pair?token=la_dev_ipc_test_99"
        assert send_deep_link_to_running_instance(cb_url, config_dir=tmp_path) is True
        assert received_urls == [cb_url]
        assert activated_count[0] == 1

        assert activate_running_instance(config_dir=tmp_path) is True
        assert activated_count[0] == 2
    finally:
        server.stop()

    assert not (tmp_path / "instance_ipc.json").exists()
    assert ping_running_instance(config_dir=tmp_path) is False


# ==============================================================================
# 3. 24-Browser & Native Game Hyper-Focus Rules + Safe Exemptions + 5s Cooldown
# ==============================================================================


def test_all_24_windows_browsers_and_native_distractors_with_exemptions() -> None:
    assert len(WINDOWS_CHROMIUM_BROWSERS) == 16
    assert len(WINDOWS_GECKO_AND_OTHER_BROWSERS) == 8
    assert len(ALL_WINDOWS_BROWSER_EXES) == 24

    # Every one of the 24 browsers visiting tiktok.com or YouTube Shorts must be caught
    for browser_exe in ALL_WINDOWS_BROWSER_EXES:
        obs = _make_obs(
            app_name="Browser",
            exe_name=browser_exe,
            domain="tiktok.com",
            window_title="For You - TikTok",
            url="https://www.tiktok.com/foryou",
        )
        assert WindowsHyperFocusRules.match_blocked_target(obs, block_level=1) == "tiktok.com"

        shorts_obs = _make_obs(
            app_name="Browser",
            exe_name=browser_exe,
            domain="youtube.com",
            window_title="Funny Clip #shorts",
            url="https://www.youtube.com/shorts/abc123xyz",
        )
        assert WindowsHyperFocusRules.match_blocked_target(shorts_obs, block_level=1) == "youtube.com/shorts"

    # Native Windows games & entertainment apps blocked at Level 1
    for game_exe in (
        "steam.exe",
        "epicgameslauncher.exe",
        "riotclientservices.exe",
        "leagueclientux.exe",
        "valorant-win64-shipping.exe",
        "robloxplayerbeta.exe",
        "genshinimpact.exe",
        "cs2.exe",
        "netflix.exe",
        "tiktok.exe",
    ):
        g_obs = _make_obs(app_name=game_exe[:-4], exe_name=game_exe, app_category="")
        assert WindowsHyperFocusRules.match_blocked_target(g_obs, block_level=1) is not None

    # Level 1 vs Level 2 messaging apps
    for comm_exe in ("discord.exe", "telegram.exe", "zalo.exe", "whatsapp.exe"):
        c_obs = _make_obs(app_name=comm_exe[:-4].title(), exe_name=comm_exe, app_category="")
        assert WindowsHyperFocusRules.match_blocked_target(c_obs, block_level=1) is None
        assert WindowsHyperFocusRules.match_blocked_target(c_obs, block_level=2) is not None

    # Safe exemptions: Google/Bing/DuckDuckGo search for "facebook", Shield URL, LifeAnalytics itself
    for search_dom, search_url, search_title in (
        ("google.com", "https://www.google.com/search?q=facebook", "facebook - Google Search"),
        ("bing.com", "https://www.bing.com/search?q=tiktok", "tiktok - Search - Microsoft\u200b Edge"),
        ("duckduckgo.com", "https://duckduckgo.com/?q=reddit", "reddit at DuckDuckGo"),
    ):
        s_obs = _make_obs(
            app_name="Microsoft Edge",
            exe_name="msedge.exe",
            domain=search_dom,
            window_title=search_title,
            url=search_url,
        )
        assert (
            WindowsHyperFocusRules.match_blocked_target(
                s_obs,
                block_level=2,
                dynamic_targets={search_dom},
            )
            is None
        )

    self_obs = _make_obs(app_name="LifeAnalytics", exe_name="lifeanalytics.exe")
    assert WindowsHyperFocusRules.match_blocked_target(self_obs, block_level=2) is None

    # Edge U+200B zero-width space title stripping
    clean_t, inf_d = infer_windows_browser_context_from_title(
        "Pull requests · hungdata/LifeAnalytics and 4 more pages - Work - Microsoft\u200b Edge"
    )
    assert "Microsoft" not in clean_t
    assert inf_d == "github.com"

    # Facebook titles containing "- Search" on Edge must NOT be misclassified as Bing search
    fb_edge_obs = _make_obs(
        app_name="Microsoft Edge",
        exe_name="msedge.exe",
        domain="",
        window_title="Groups - Search | Facebook - Microsoft\u200b Edge",
        url="",
    )
    assert WindowsHyperFocusRules.match_blocked_target(fb_edge_obs, block_level=1) == "facebook.com"

    # Facebook short/video domains (fb.com, fb.watch, fb.gg, m.facebook.com, web.facebook.com)
    for fb_dom in ("facebook.com", "fb.com", "fb.watch", "fb.gg", "m.facebook.com", "web.facebook.com"):
        fb_obs = _make_obs(
            app_name="Google Chrome",
            exe_name="chrome.exe",
            domain=fb_dom,
            window_title="Facebook",
            url=f"https://{fb_dom}/",
        )
        assert WindowsHyperFocusRules.match_blocked_target(fb_obs, block_level=1) == fb_dom

    # Deterministic 5.0s grace cooldown gate
    fake_now = [10.0]
    gate = GraceCooldownGate(clock=lambda: fake_now[0])
    assert gate.is_active() is False
    gate.mark(5.0)
    assert gate.is_active() is True
    fake_now[0] = 14.9
    assert gate.is_active() is True
    fake_now[0] = 15.01
    assert gate.is_active() is False


# ==============================================================================
# 4. WindowsAgentViewModel: PKCE Pairing, Heartbeat, Permissions & 0.6s Guard
# ==============================================================================


class _MockWinAdapter:
    def __init__(self, initial_obs: NativeWindowsObservation) -> None:
        self.obs = initial_obs
        self.redirect_calls: list[tuple[str, str, int]] = []
        self.minimized_hwnds: list[int] = []
        self.restored_hwnds: list[int] = []
        self.redirect_succeeds = False

    def collect_observation(self, enrich_browser: bool = True) -> NativeWindowsObservation:
        return self.obs

    def redirect_browser_tab(
        self,
        exe_name: str,
        blocked_domain: str,
        dashboard_url: str,
        hwnd: int,
    ) -> bool:
        self.redirect_calls.append((exe_name, blocked_domain, hwnd))
        return self.redirect_succeeds

    def minimize_window(self, hwnd: int) -> bool:
        self.minimized_hwnds.append(hwnd)
        return True

    def restore_window(self, hwnd: int) -> bool:
        self.restored_hwnds.append(hwnd)
        return True


def test_agent_vm_pkce_pairing_heartbeat_permissions_and_2layer_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Force fallback adapter path so our injected _MockWinAdapter controls telemetry deterministically
    monkeypatch.setattr("windows_app.agent_vm._load_win32_telemetry_module", lambda: None)

    cfg = WindowsAppConfig(config_dir=tmp_path, registry_sync=InMemoryConfigRegistrySync(), env={})
    fake_clock = [0.0]
    opened_urls: list[str] = []
    opened_settings: list[str] = []
    http_calls: list[tuple[str, str, dict[str, Any] | None]] = []

    pending_prompt_flag = [True]

    def _fake_http(
        method: str,
        url: str,
        headers: dict[str, str],
        body: dict[str, Any] | None,
        timeout_sec: float,
    ) -> tuple[int, dict[str, Any]]:
        http_calls.append((method, url, body))
        if url.endswith("/api/v1/auth/pair-sessions/init"):
            assert body is not None
            assert len(body["claim_challenge"]) == 64
            return 200, {"status": "pending", "pair_code": body["pair_code"]}
        if url.endswith("/api/v1/auth/pair-sessions/claim"):
            assert body is not None
            expected_ch = hashlib.sha256(body["claim_verifier"].encode("utf-8")).hexdigest()
            assert expected_ch == vm.active_claim_challenge
            return 200, {
                "status": "approved",
                "device_token": "la_dev_pkce_verified_777",
                "user_id": "usr_pkce_01",
            }
        if url.endswith("/api/v1/live/heartbeat"):
            assert body is not None
            assert body["source"] == "windows_native_app"
            assert body["os_platform"] == "windows"
            assert "uia_available" in body
            should_prompt = pending_prompt_flag[0]
            pending_prompt_flag[0] = False
            return 200, {
                "status": "merged_active",
                "trigger_permission_prompt": should_prompt,
                "focustime": {"is_active": vm.focus_time_active, "should_block": False},
            }
        if "/api/v1/live/status" in url:
            return 200, {
                "current_activity": {
                    "is_tracking": True,
                    "is_idle": False,
                    "app_name": adapter.obs.app_name,
                    "domain": adapter.obs.domain,
                    "category": "Coding",
                    "productivity_level": 2,
                    "streak_sec": 420.0,
                },
                "today": {
                    "productivity_pulse": 86.0,
                    "focus_work_sec": 3600.0,
                    "goal_pace_message": "On pace",
                    "distraction_shifts_per_hour": 0.5,
                    "comm_shifts_per_hour": 1.0,
                    "focus_sessions_completed": 2,
                },
                "focustime": {
                    "is_active": vm.focus_time_active,
                    "remaining_sec": vm.focus_time_remaining_sec,
                    "block_level": vm.active_block_level,
                    "target_minutes": vm.selected_minutes,
                    "blocked_attempts": vm.blocked_attempts,
                },
                "live_ai_suggestion": {
                    "headline": "Giữ nhịp lập trình sâu trên Windows",
                    "suggestion": "Tiếp tục chu kỳ hiện tại.",
                    "provider": "rule_fallback",
                },
                "permissions": {"pending_prompt": False},
            }
        return 200, {"status": "ok"}

    adapter = _MockWinAdapter(_make_obs(hwnd=501))
    shield_events: list[tuple[str, str]] = []

    vm = WindowsAgentViewModel(
        config=cfg,
        http_client=_fake_http,
        telemetry_adapter=adapter,
        browser_opener=opened_urls.append,
        settings_opener=lambda uri: (opened_settings.append(uri) or True),
        clock=lambda: fake_clock[0],
    )
    vm.on_present_shield = lambda target, exe, _hwnd: shield_events.append(("present", f"{target}:{exe}"))
    vm.on_dismiss_shield = lambda: shield_events.append(("dismiss", ""))

    # 1. Google PKCE pairing flow
    assert vm.heartbeat_interval_sec == 5.0
    pair_info = vm.begin_google_browser_pairing(open_browser=True)
    assert len(pair_info["pair_code"]) == 8
    assert len(opened_urls) == 1 and "os=windows" in opened_urls[0]
    assert vm.poll_pair_session_once() == "approved"
    assert vm.is_authenticated is True
    assert cfg.device_token == "la_dev_pkce_verified_777"
    # First heartbeat fired on pairing completion and handled `trigger_permission_prompt` -> `ms-settings:privacy-appdiagnostics`
    assert opened_settings == ["ms-settings:privacy-appdiagnostics"]
    assert vm.open_windows_taskbar_settings() is True
    assert vm.open_windows_startup_settings() is True
    assert opened_settings[-2:] == ["ms-settings:taskbar", "ms-settings:startupapps"]
    assert vm.last_productive_hwnd == 501

    # 2. 5.0s HTTPS cloud heartbeat throttle (at +2.0s only local telemetry runs, at +5.2s cloud POST fires)
    hb_count_before = sum(1 for _, u, _ in http_calls if u.endswith("/api/v1/live/heartbeat"))
    fake_clock[0] = 2.0
    vm.tick_heartbeat()
    hb_count_mid = sum(1 for _, u, _ in http_calls if u.endswith("/api/v1/live/heartbeat"))
    assert hb_count_mid == hb_count_before

    fake_clock[0] = 5.5
    vm.tick_heartbeat()
    hb_count_after = sum(1 for _, u, _ in http_calls if u.endswith("/api/v1/live/heartbeat"))
    assert hb_count_after == hb_count_before + 1

    # 3. 0.6s 2-Layer Hyper-Focus Guard: native game minimized + floating shield + Esc/Return 5.0s cooldown
    vm.start_focus_time(minutes=30, block_level=2)
    adapter.obs = _make_obs(
        app_name="VALORANT",
        exe_name="valorant-win64-shipping.exe",
        app_category="windows.category.games",
        hwnd=999,
    )
    fake_clock[0] = 10.0
    res = vm.tick_fast_hyperfocus_guard()
    assert res == "presented_shield"
    assert adapter.minimized_hwnds == [999]
    assert vm.shield_visible is True
    assert vm.blocked_attempts == 1

    ret = vm.dismiss_shield_and_return_to_work()
    assert ret["restored_hwnd"] == 501
    assert adapter.restored_hwnds == [501]
    assert vm.shield_visible is False
    assert vm.grace_cooldown.is_active() is True

    # During 5.0s grace cooldown, guard does not re-trigger
    fake_clock[0] = 13.0
    assert vm.tick_fast_hyperfocus_guard() == "grace_cooldown"

    # After 5.0s cooldown expires, Layer 1 browser redirect succeeds without needing shield
    fake_clock[0] = 16.0
    adapter.redirect_succeeds = True
    adapter.obs = _make_obs(
        app_name="Google Chrome",
        exe_name="chrome.exe",
        domain="facebook.com",
        window_title="Facebook",
        url="https://www.facebook.com/",
        hwnd=888,
    )
    assert vm.tick_fast_hyperfocus_guard() == "redirected_browser_tab"
    assert adapter.redirect_calls == [("chrome.exe", "facebook.com", 888)]
    assert vm.shield_visible is False

    # 4. Deep-link parser rejects unsafe backend override while extracting token
    dl = parse_lifeanalytics_deep_link(
        "lifeanalytics://pair?token=la_dev_dl_88&backend=javascript:evil()&dashboard=https://deep-work-time.streamlit.app"
    )
    assert dl is not None
    assert dl["device_token"] == "la_dev_dl_88"
    assert "backend_url" not in dl
    assert dl["dashboard_url"] == "https://deep-work-time.streamlit.app"


# ==============================================================================
# 5. SPI_GETWORKAREA Multi-Edge Popover Anchoring, ICO, PowerShell & CLI Probes
# ==============================================================================


def test_popover_workarea_anchoring_all_four_taskbar_edges() -> None:
    screen = ScreenBounds(0, 0, 1920, 1080)

    # Bottom taskbar
    work_bottom = ScreenBounds(0, 0, 1920, 1032)
    assert detect_taskbar_edge(screen, work_bottom) == "bottom"
    bx, by, bw, bh = compute_popover_anchor_rect(screen, work_bottom, cursor_pos=(1890, 1055), popover_height=600)
    assert bw == POPOVER_WIDTH
    assert bx + bw <= work_bottom.right - 8
    assert by + bh == work_bottom.bottom - 8

    # Top taskbar
    work_top = ScreenBounds(0, 48, 1920, 1080)
    assert detect_taskbar_edge(screen, work_top) == "top"
    tx, ty, _, _ = compute_popover_anchor_rect(screen, work_top, cursor_pos=(10, 20), popover_height=600)
    assert tx >= work_top.left + 8
    assert ty == work_top.top + 8

    # Left taskbar
    work_left = ScreenBounds(72, 0, 1920, 1080)
    assert detect_taskbar_edge(screen, work_left) == "left"
    lx, ly, _, lh = compute_popover_anchor_rect(screen, work_left, cursor_pos=(30, 1070), popover_height=600)
    assert lx == work_left.left + 8
    assert ly + lh <= work_left.bottom - 8

    # Right taskbar
    work_right = ScreenBounds(0, 0, 1848, 1080)
    assert detect_taskbar_edge(screen, work_right) == "right"
    rx, _, rw, _ = compute_popover_anchor_rect(screen, work_right, cursor_pos=(1880, 500), popover_height=600)
    assert rx + rw == work_right.right - 8


def test_generated_app_icon_ico_multi_size_structure(tmp_path: Path) -> None:
    ico_path = generate_windows_ico(tmp_path / "AppIcon.ico")
    raw = ico_path.read_bytes()
    assert raw[:4] == b"\x00\x00\x01\x00"
    reserved, ico_type, count = struct.unpack("<HHH", raw[:6])
    assert (reserved, ico_type, count) == (0, 1, len(WINDOWS_ICO_SIZES))
    assert WINDOWS_ICO_SIZES == (16, 24, 32, 48, 64, 128, 256)

    recorded_widths: list[int] = []
    for idx in range(count):
        off = 6 + idx * 16
        b_width = raw[off]
        recorded_widths.append(256 if b_width == 0 else b_width)
    assert tuple(recorded_widths) == WINDOWS_ICO_SIZES


def test_contract_c_cli_headless_once_shield_self_test_and_ui_previews(tmp_path: Path) -> None:
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT),
        "LIFE_ANALYTICS_CONFIG_DIR": str(tmp_path / "cfg"),
        "LIFE_ANALYTICS_NO_REGISTRY": "1",
    }

    # 1. `--headless-once` (including `--out` UTF-8 file emission for Windows --noconsole builds)
    head_out_file = tmp_path / "headless_out.json"
    p_head = subprocess.run(
        [sys.executable, "-m", "windows_app", "--headless-once", "--out", str(head_out_file)],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
        check=True,
    )
    head_json = json.loads(p_head.stdout.strip())
    assert json.loads(head_out_file.read_text(encoding="utf-8")) == head_json
    assert head_json["source"] == "windows_native_app"
    assert head_json["os_platform"] == "windows"
    assert head_json["supported_browsers_count"] == 24
    assert head_json["idle_seconds"] >= 0.0
    assert isinstance(head_json["is_audible"], bool)
    assert isinstance(head_json["uia_available"], bool)
    assert len(head_json["app_name"]) > 0

    # 2. `--verify-shield-self-test`
    direct_report = verify_windows_shield_self_test()
    assert direct_report["status"] == "ok"

    p_shield = subprocess.run(
        [sys.executable, "-m", "windows_app", "--verify-shield-self-test"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
        check=True,
    )
    shield_json = json.loads(p_shield.stdout.strip())
    assert shield_json["status"] == "ok"
    assert shield_json["window_width"] == SHIELD_WIDTH == 560
    assert shield_json["window_height"] == SHIELD_HEIGHT == 390
    assert shield_json["non_background_pixels"] > 2000
    assert shield_json["cobalt_bottom_pixels"] > 300

    # 3. `--render-ui-preview <dir>`
    preview_dir = tmp_path / "previews"
    subprocess.run(
        [sys.executable, "-m", "windows_app", "--render-ui-preview", str(preview_dir)],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=15.0,
        check=True,
    )
    from PIL import Image

    for fname in (
        "08_windows_popover.png",
        "09_windows_shield.png",
        "10_windows_popover_permissions_needed.png",
        "11_windows_popover_extreme_edge.png",
        "12_windows_shield_compact_560x390.png",
    ):
        fpath = preview_dir / fname
        assert fpath.exists(), f"Missing rendered preview {fname}"
        assert fpath.stat().st_size > 10_000, f"{fname} too small ({fpath.stat().st_size} bytes)"
        with Image.open(fpath) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            assert w >= 388 and h >= 390
            top_px = rgb.getpixel((12, 12))
            assert min(top_px) >= 235, f"{fname} top-left pixel not Daylight Porcelain: {top_px}"
            if fname in ("09_windows_shield.png", "12_windows_shield_compact_560x390.png"):
                raw = rgb.tobytes()
                non_bg = 0
                cobalt = 0
                for idx in range(0, len(raw), 3):
                    r, g, b = raw[idx], raw[idx + 1], raw[idx + 2]
                    if r < 230 or g < 230 or b < 230:
                        non_bg += 1
                    if b > 180 and (b - r) > 90:
                        cobalt += 1
                assert non_bg > 5000, f"{fname} appears blank (non_bg={non_bg})"
                assert cobalt > 500, f"{fname} missing cobalt CTA pixels (cobalt={cobalt})"

    # 4. `--pair-url` CLI offline persistence
    p_pair = subprocess.run(
        [sys.executable, "-m", "windows_app", "--pair-url", "lifeanalytics://pair?token=la_dev_cli_55"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
        check=True,
    )
    pair_out = json.loads(p_pair.stdout.strip())
    assert pair_out["status"] == "persisted_offline"
    assert pair_out["paired"] is True


def test_powershell_scripts_and_non_locking_safety_invariants() -> None:
    for ps_name in ("build_windows.ps1", "install_windows.ps1"):
        ps_path = WINDOWS_APP_DIR / ps_name
        txt = ps_path.read_text(encoding="utf-8")
        assert '$ErrorActionPreference = "Stop"' in txt
        assert txt.count("{") == txt.count("}"), f"Unbalanced braces in {ps_name}"
        assert txt.count("(") == txt.count(")"), f"Unbalanced parentheses in {ps_name}"

    build_txt = (WINDOWS_APP_DIR / "build_windows.ps1").read_text(encoding="utf-8")
    assert "--noconsole" in build_txt
    assert "--icon" in build_txt
    assert "LifeAnalytics-Windows.zip" in build_txt
    assert "SHA256" in build_txt

    install_txt = (WINDOWS_APP_DIR / "install_windows.ps1").read_text(encoding="utf-8")
    assert r"Programs\LifeAnalytics" in install_txt
    assert "LifeAnalytics.lnk" in install_txt
    assert "--register-protocol" in install_txt
    assert "--enable-autostart" in install_txt

    # Ensure zero process-termination or input-locking Win32 calls exist in windows_app runtime modules
    forbidden_calls = ("Block" + "Input", "Terminate" + "Process", ".screen" + "Saver")
    for py_file in WINDOWS_APP_DIR.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        for forbidden in forbidden_calls:
            assert forbidden not in src, f"Forbidden locking/killing API {forbidden} found in {py_file.name}"

    # Verify thread-safe UI queue marshaling & direct 1-click Windows permission shortcuts exist in live Tray UI
    tray_src = (WINDOWS_APP_DIR / "tray_and_ui.py").read_text(encoding="utf-8")
    assert "_ui_queue" in tray_src
    assert "_drain_ui_queue" in tray_src
    assert "TaskbarCreated" in tray_src
    assert "Cấp quyền tự động (Mở App diagnostics)" in tray_src
    assert "open_windows_taskbar_settings" in tray_src
    assert "open_windows_startup_settings" in tray_src
    assert "relaunch_elevated_uac" in tray_src
    assert "request_permissions_now" in tray_src

    # Verify IUIAutomation::get_ControlViewWalker uses vtable slot 14 (never 2-arg CreateTreeWalker slot 13)
    win32_src = (REPO_ROOT / "desktop_agent" / "win32_telemetry.py").read_text(encoding="utf-8")
    assert "get_ControlViewWalker" in win32_src
    assert "_com_vtable_fn(\n                    p_uia,\n                    14," in win32_src
    # Verify Win64-safe SendInput union, WM_CHAR fallback, modifier guard & no stale shield cache write
    assert "class _MOUSEINPUT(ctypes.Structure):" in win32_src
    assert "class _KEYBDINPUT(ctypes.Structure):" in win32_src
    assert "class _HARDWAREINPUT(ctypes.Structure):" in win32_src
    assert "self.user32.SendInput" in win32_src
    assert "WM_CHAR" in win32_src
    assert "GetAsyncKeyState" in win32_src
    assert "_cache_put_uia_url(id(self), target_hwnd, title, shield_url)" not in win32_src

    # Codebase directory invariants
    assert not (REPO_ROOT / "clients").exists()
    assert not (REPO_ROOT / "browser_extension").exists()


def test_windows_youtube_per_video_blocking_never_poisons_study_links(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from windows_app.hyperfocus import extract_youtube_video_id

    monkeypatch.setattr("windows_app.agent_vm._load_win32_telemetry_module", lambda: None)

    assert extract_youtube_video_id("https://www.youtube.com/watch?v=GAME9998887&t=15s") == "GAME9998887"
    assert extract_youtube_video_id("https://youtu.be/STUDY111222") == "STUDY111222"

    cfg = WindowsAppConfig(
        config_dir=tmp_path,
        registry_sync=InMemoryConfigRegistrySync(),
        env={"LIFE_ANALYTICS_DEVICE_TOKEN": "la_dev_yt_win_01"},
    )
    game_obs = _make_obs(
        app_name="Google Chrome",
        exe_name="chrome.exe",
        domain="youtube.com",
        window_title="Valorant Highlight - YouTube",
        url="https://www.youtube.com/watch?v=GAME9998887",
        hwnd=701,
    )
    adapter = _MockWinAdapter(game_obs)
    adapter.redirect_succeeds = True

    def _fake_yt_http(method: str, url: str, headers: dict, body: dict | None, timeout: float) -> tuple[int, dict]:
        if url.endswith("/api/v1/live/heartbeat"):
            return 200, {
                "status": "started_active",
                "focustime": {
                    "is_active": True,
                    "should_block": True,
                    "blocked_target": "youtube.com/watch?v=GAME9998887",
                    "dynamic_block_key": "yt:v:game9998887",
                },
            }
        return 200, {
            "current_activity": {"is_tracking": True, "app_name": "Google Chrome", "domain": "youtube.com"},
            "today": {},
            "focustime": {"is_active": True, "remaining_sec": 1200, "block_level": 1},
            "live_ai_suggestion": {},
        }

    vm = WindowsAgentViewModel(config=cfg, http_client=_fake_yt_http, telemetry_adapter=adapter)
    vm.focus_time_active = True
    vm.tick_heartbeat(force_cloud=True)

    # Bare 'youtube.com' must NEVER enter dynamic_blocked_targets
    assert "youtube.com" not in vm.dynamic_blocked_targets
    assert "yt:v:game9998887" in vm.dynamic_blocked_targets

    # Re-opening the same gaming video is caught immediately in <0.6s
    assert (
        WindowsHyperFocusRules.match_blocked_target(
            game_obs,
            block_level=1,
            extra_domains=["youtube.com"],
            dynamic_targets=vm.dynamic_blocked_targets,
        )
        == "youtube.com/watch?v=GAME9998887"
    )

    # Opening a study YouTube video right afterward is completely ALLOWED (None)
    study_obs = _make_obs(
        app_name="Google Chrome",
        exe_name="chrome.exe",
        domain="youtube.com",
        window_title="MIT 6.006 Introduction to Algorithms - YouTube",
        url="https://www.youtube.com/watch?v=STUDY111222",
        hwnd=701,
    )
    assert (
        WindowsHyperFocusRules.match_blocked_target(
            study_obs,
            block_level=2,
            extra_domains=["youtube.com"],
            dynamic_targets=vm.dynamic_blocked_targets,
        )
        is None
    )


def test_guard_lets_a_jitai_pass_through_until_it_expires(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Agent + real backend: block -> pass granted on the shield page -> open -> blocked again."""
    from urllib.parse import urlsplit

    from fastapi.testclient import TestClient

    from backend.app.main import app, repo

    monkeypatch.setattr("windows_app.agent_vm._load_win32_telemetry_module", lambda: None)
    repo.reset()
    client = TestClient(app)

    def _http(method: str, url: str, headers: dict, body: dict | None, timeout: float) -> tuple[int, dict]:
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        resp = client.request(method, path, json=body)
        return resp.status_code, resp.json()

    def _tab(domain: str, url: str = "", title: str = "") -> NativeWindowsObservation:
        return _make_obs(
            app_name="Google Chrome", exe_name="chrome.exe", app_category="", hwnd=888,
            domain=domain, url=url or f"https://{domain}/", window_title=title or domain,
        )

    clock = [0.0]
    adapter = _MockWinAdapter(_tab("github.com"))
    adapter.redirect_succeeds = True
    cfg = WindowsAppConfig(
        config_dir=tmp_path,
        registry_sync=InMemoryConfigRegistrySync(),
        env={"LIFE_API_KEY": "unit-test-key", "LIFE_BACKEND_URL": "https://api.example.com"},
    )
    vm = WindowsAgentViewModel(
        config=cfg, http_client=_http, telemetry_adapter=adapter,
        browser_opener=lambda _u: None, settings_opener=lambda _u: True, clock=lambda: clock[0],
    )
    assert vm.is_authenticated and vm.heartbeat_interval_sec == 5.0
    uid = cfg.user_id
    client.post(
        "/api/v1/focustime/start",
        json={"user_id": uid, "target_minutes": 30, "intervention_mode": "jitai"},
    )
    vm.tick_heartbeat()
    assert vm.focus_time_active

    clock[0] = 10.0
    adapter.obs = _tab("facebook.com")
    assert vm.tick_fast_hyperfocus_guard() == "redirected_browser_tab"

    # The pass is granted while the shield page is in front, 1s after the last cloud sync.
    vm.tick_heartbeat()
    clock[0] = 11.0
    adapter.obs = _tab(
        "deep-work-time.streamlit.app",
        "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com",
    )
    granted = client.post(
        "/api/v1/focustime/exception",
        json={"user_id": uid, "domain": "facebook.com", "reason": "xem tin nhắn nhóm"},
    )
    assert granted.status_code == 200
    vm.tick_heartbeat()

    clock[0] = 13.0
    vm.last_productive_hwnd = 501
    for host in ("facebook.com", "m.facebook.com"):
        adapter.obs = _tab(host)
        assert vm.tick_fast_hyperfocus_guard() == "snoozed"
    assert vm.last_productive_hwnd == 501  # an opened distraction is still not "work"
    adapter.obs = _tab("tiktok.com")
    assert vm.tick_fast_hyperfocus_guard() == "redirected_browser_tab"

    clock[0] = 11.0 + 121.0
    adapter.obs = _tab("facebook.com")
    assert vm.tick_fast_hyperfocus_guard() == "redirected_browser_tab"

    # Per-video YouTube keys follow the backend's `yt:v:<id>` form.
    vm.snoozed_until = {"yt:v:dqw4w9wgxcq": clock[0] + 60}
    video = _tab("youtube.com", "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert vm._is_snoozed(video, "youtube.com/watch?v=dQw4w9WgXcQ")
    assert not vm._is_snoozed(_tab("youtube.com", "https://www.youtube.com/watch?v=aaaaaaaaaaa"), "YouTube")
    repo.reset()


def test_openrouter_verdict_sends_entertainment_sites_to_the_shield(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unknown site -> backend asks OpenRouter -> the agent redirects entertainment, leaves the rest alone."""
    from urllib.parse import urlsplit

    import requests
    from fastapi.testclient import TestClient

    from backend.app.main import app, repo
    from ml_engine.openai_service import OpenAIStudyCoach

    monkeypatch.setattr("windows_app.agent_vm._load_win32_telemetry_module", lambda: None)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-unit-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-must-not-be-used")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    monkeypatch.setattr(OpenAIStudyCoach, "_shared_cache", {})
    repo.reset()
    calls: list[str] = []

    class _Resp:
        def __init__(self, content: str) -> None:
            self.content = content

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": self.content}}]}

    def _ai(url: str, headers: dict, json: dict, timeout: float) -> _Resp:  # noqa: A002, ARG001
        assert url == "https://openrouter.ai/api/v1/chat/completions"
        assert headers["Authorization"] == "Bearer sk-or-v1-unit-test"
        assert json["model"] == "openai/gpt-4o-mini"
        prompt = json["messages"][1]["content"]
        if "CẢ WEBSITE" not in prompt:  # background live nudge, not a site verdict
            return _Resp('{"headline": "h", "suggestion": "s", "recommended_action": "keep_going"}')
        calls.append(prompt)
        # -1 on purpose: an entertainment verdict blocks even when the model is mild about the level.
        if "CẢ WEBSITE rophim-demo.vn" in prompt:
            return _Resp('{"category": "Entertainment", "productivity_level": -1, "confidence": 0.95}')
        return _Resp('{"category": "Other", "productivity_level": 0, "confidence": 0.9}')

    monkeypatch.setattr(requests, "post", _ai)
    client = TestClient(app)

    def _http(method: str, url: str, headers: dict, body: dict | None, timeout: float) -> tuple[int, dict]:
        parts = urlsplit(url)
        resp = client.request(method, parts.path + (f"?{parts.query}" if parts.query else ""), json=body)
        return resp.status_code, resp.json()

    def _tab(domain: str, page: str) -> NativeWindowsObservation:
        return _make_obs(
            app_name="Google Chrome", exe_name="chrome.exe", app_category="", hwnd=888,
            domain=domain, url=f"https://{domain}/{page}", window_title=page,
        )

    clock = [0.0]
    adapter = _MockWinAdapter(_tab("github.com", "repo"))
    adapter.redirect_succeeds = True
    cfg = WindowsAppConfig(
        config_dir=tmp_path,
        registry_sync=InMemoryConfigRegistrySync(),
        env={"LIFE_API_KEY": "unit-test-key", "LIFE_BACKEND_URL": "https://api.example.com"},
    )
    vm = WindowsAgentViewModel(
        config=cfg, http_client=_http, telemetry_adapter=adapter,
        browser_opener=lambda _u: None, settings_opener=lambda _u: True, clock=lambda: clock[0],
    )

    # Hyper Focus off: the site is judged but never blocked.
    adapter.obs = _tab("rophim-demo.vn", "tap-1")
    vm.tick_heartbeat()
    assert len(calls) == 1 and not vm.dynamic_blocked_targets

    client.post("/api/v1/focustime/start", json={"user_id": cfg.user_id, "target_minutes": 30})
    clock[0] = 10.0
    adapter.obs = _tab("github.com", "repo")
    vm.tick_heartbeat()
    assert vm.focus_time_active

    # A neutral site stays open, and its other pages cost no further AI call.
    for second, page in ((12.0, "trang-a"), (18.0, "trang-b")):
        clock[0] = second
        adapter.obs = _tab("baochi-demo.vn", page)
        vm.tick_heartbeat()
        assert vm.tick_fast_hyperfocus_guard() is None
    assert len(calls) == 2

    # 2s after the last sync (the cloud cadence is 5s) a newly opened site is still checked at once.
    clock[0] = 20.0
    adapter.obs = _tab("rophim-demo.vn", "tap-2")
    vm.tick_heartbeat()
    assert "rophim-demo.vn" in vm.dynamic_blocked_targets
    assert adapter.redirect_calls == [("chrome.exe", "rophim-demo.vn", 888)]
    assert len(calls) == 2

    # Background nudges stop at half the daily quota, so site verdicts still have calls left.
    half = repo.get_ai_quota_status(cfg.user_id)["daily_limit"] // 2
    repo.ai_quota_by_user[cfg.user_id]["used"] = half
    repo.live_ai_suggestions.pop(cfg.user_id, None)
    vm.fetch_live_status()
    assert cfg.user_id not in repo.ai_in_flight
    assert repo.can_use_server_openai(cfg.user_id)

    # The user's own rule beats the AI.
    repo.rule_overrides[cfg.user_id] = {"rophim-demo.vn": {"productivity_level": 1, "category": "Entertainment"}}
    allowed = client.post(
        "/api/v1/live/heartbeat",
        json=adapter.obs.to_heartbeat_payload(user_id=cfg.user_id),
    ).json()
    assert allowed["focustime"]["should_block"] is False
    repo.reset()


def test_popover_refresh_updates_widgets_in_place(tmp_path: Path) -> None:
    """The 2s status refresh must not recreate the panel: that made it flicker."""
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    try:
        cfg = WindowsAppConfig(
            config_dir=tmp_path,
            registry_sync=InMemoryConfigRegistrySync(),
            env={"LIFE_ANALYTICS_DEVICE_TOKEN": "la_dev_flicker_01"},
        )
        app = WindowsTrayApplication(WindowsAgentViewModel(config=cfg))
        app.root, app.popover_win = root, tk.Toplevel(root)

        def texts(widget: Any) -> list[str]:
            own = [str(widget.cget("text"))] if widget.winfo_class() in {"Label", "Button"} else []
            return own + [t for child in widget.winfo_children() for t in texts(child)]

        app._rebuild_popover_contents()
        (panel,) = app.popover_win.winfo_children()
        app.vm.pulse_score, app.vm.focus_time_active, app.vm.focus_time_remaining_sec = 73.0, True, 60
        app._rebuild_popover_contents()
        assert app.popover_win.winfo_children() == [panel]
        assert "73" in texts(panel)
        assert any(t.startswith("Dừng Hyper Focus") for t in texts(panel))

        # Buttons still work after an in-place update, and signing out swaps in the login panel.
        app.vm.focus_time_active = False
        app._rebuild_popover_contents()
        find = lambda w, t: [w] if w.winfo_class() == "Button" and w.cget("text") == t else [  # noqa: E731
            hit for c in w.winfo_children() for hit in find(c, t)
        ]
        find(panel, "50 phút")[0].invoke()
        assert app.vm.selected_minutes == 50
        app.vm.is_authenticated = False
        app._rebuild_popover_contents()
        assert app.popover_win.winfo_children() != [panel]
        assert "Đăng nhập bằng Google" in texts(app.popover_win)
    finally:
        root.destroy()


def test_guard_blocks_the_same_site_again_after_a_redirect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: the shield URL stayed cached under the title "Facebook", so only the first visit was blocked."""
    from desktop_agent import win32_telemetry as tel

    class _Browser:
        url = "https://www.facebook.com/"
        redirects = 0

        get_foreground_window = staticmethod(lambda: 888)
        get_window_text = staticmethod(lambda _h: "Facebook - Google Chrome")  # the title lags behind the URL
        get_window_pid = staticmethod(lambda _h: 4100)
        get_process_image_path = staticmethod(lambda _p: r"C:\Program Files\Google\Chrome\Application\chrome.exe")

        def read_browser_address_bar(self, *_a: Any) -> tuple[str, bool]:
            return self.url, True

        def redirect_browser_tab(self, _hwnd: int, _exe: str, shield_url: str) -> bool:
            self.redirects += 1
            self.url = shield_url
            return True

    monkeypatch.setattr(tel, "_UIA_CACHE_TTL_SEC", 0.05)
    tel.clear_uia_address_cache()
    browser, clock = _Browser(), [10.0]
    vm = WindowsAgentViewModel(
        config=WindowsAppConfig(config_dir=tmp_path, registry_sync=InMemoryConfigRegistrySync(), env={}),
        http_client=lambda *_a: (200, {}),
        telemetry_adapter=browser,
        clock=lambda: clock[0],
    )
    vm.focus_time_active = True
    for visit in range(1, 4):
        browser.url = "https://www.facebook.com/"
        time.sleep(0.06)
        clock[0] += 5
        assert vm.tick_fast_hyperfocus_guard() == "redirected_browser_tab", f"visit {visit}"
        clock[0] += 5
        time.sleep(0.06)
        assert vm.tick_fast_hyperfocus_guard() is None
    assert browser.redirects == 3
