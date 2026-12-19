"""
`WindowsAgentViewModel` — Core State, Google PKCE Browser Pairing, 2.0s Local Telemetry,
5.0s Cloud Heartbeat Streaming, and 0.6s 2-Layer Hyper-Focus Enforcer for Windows 10/11.

Dynamically imports `desktop_agent.win32_telemetry` with a built-in fallback adapter so
parallel compilation and cross-OS execution on macOS, Linux, and Windows always succeed.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import platform
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from windows_app.config import WindowsAppConfig, is_safe_http_endpoint
from windows_app.hyperfocus import (
    ALL_WINDOWS_BROWSER_EXES,
    GraceCooldownGate,
    WindowsHyperFocusRules,
    extract_youtube_video_id,
    infer_windows_browser_context_from_title,
    is_mixed_youtube_host,
    is_safe_search_or_shield_domain,
    is_windows_browser_exe,
    normalize_exe_name,
)

SUPPORTED_WINDOWS_BROWSERS_COUNT = len(ALL_WINDOWS_BROWSER_EXES)  # 24
_FRIENDLY_PAIR_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
WINDOWS_PRIVACY_APPDIAGNOSTICS_URI = "ms-settings:privacy-appdiagnostics"
WINDOWS_TASKBAR_SETTINGS_URI = "ms-settings:taskbar"
WINDOWS_STARTUP_APPS_URI = "ms-settings:startupapps"
WINDOWS_PRIVACY_ROOT_URI = "ms-settings:privacy"


@dataclass
class NativeWindowsObservation:
    """Normalized Windows desktop observation fulfilling Contract C (`--headless-once` & heartbeat)."""

    source: str
    os_platform: str
    supported_browsers_count: int
    hwnd: int
    pid: int
    app_name: str
    app_category: str
    exe_name: str
    exe_path: str
    bundle_id: str
    domain: str
    window_title: str
    url: str
    idle_seconds: float
    is_audible: bool
    is_locked: bool
    uia_available: bool
    ax_trusted: bool
    automation_status: str
    timestamp: str

    def to_headless_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "os_platform": self.os_platform,
            "supported_browsers_count": self.supported_browsers_count,
            "app_name": self.app_name,
            "app_category": self.app_category,
            "exe_name": self.exe_name,
            "bundle_id": self.bundle_id,
            "pid": self.pid,
            "domain": self.domain,
            "window_title": self.window_title,
            "url": self.url,
            "idle_seconds": round(max(0.0, float(self.idle_seconds)), 2),
            "is_audible": bool(self.is_audible),
            "uia_available": bool(self.uia_available),
            "ax_trusted": bool(self.ax_trusted),
            "automation_status": self.automation_status,
            "timestamp": self.timestamp,
        }

    def to_heartbeat_payload(self, user_id: str = "local_user") -> dict[str, Any]:
        return {
            "user_id": user_id,
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": self.app_name,
            "app_category": self.app_category,
            "domain": self.domain,
            "window_title": self.window_title,
            "url": self.url,
            "idle_seconds": round(max(0.0, float(self.idle_seconds)), 2),
            "is_audible": bool(self.is_audible),
            "uia_available": bool(self.uia_available),
            "ax_trusted": bool(self.ax_trusted),
            "automation_status": self.automation_status,
            "timestamp": self.timestamp,
        }


def _load_win32_telemetry_module() -> Any | None:
    """Dynamically load `desktop_agent.win32_telemetry` if present; return `None` otherwise."""
    try:
        return importlib.import_module("desktop_agent.win32_telemetry")
    except Exception:  # noqa: BLE001
        return None


def _builtin_win32_or_host_fallback_observation(enrich_browser: bool = True) -> NativeWindowsObservation:
    """
    Zero-mock real host fallback collector used when `desktop_agent.win32_telemetry`
    is not yet merged or when running `--headless-once` on a non-Windows CI/dev host.
    """
    now_iso = datetime.now(timezone.utc).isoformat()

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32

            hwnd = int(user32.GetForegroundWindow() or 0)
            pid_dword = wintypes.DWORD(0)
            if hwnd:
                user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid_dword))
            pid = int(pid_dword.value)

            length = int(user32.GetWindowTextLengthW(wintypes.HWND(hwnd)) or 0) if hwnd else 0
            title_buf = ctypes.create_unicode_buffer(length + 2)
            if hwnd and length > 0:
                user32.GetWindowTextW(wintypes.HWND(hwnd), title_buf, length + 1)
            raw_title = title_buf.value.strip()

            exe_path = ""
            exe_name = ""
            if pid > 0:
                h_proc = kernel32.OpenProcess(0x1000, False, wintypes.DWORD(pid))
                if h_proc:
                    try:
                        path_buf = ctypes.create_unicode_buffer(1024)
                        sz = wintypes.DWORD(1024)
                        if kernel32.QueryFullProcessImageNameW(h_proc, 0, path_buf, ctypes.byref(sz)):
                            exe_path = path_buf.value
                            exe_name = normalize_exe_name(exe_path)
                    finally:
                        kernel32.CloseHandle(h_proc)

            class _LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            idle_sec = 0.0
            if user32.GetLastInputInfo(ctypes.byref(lii)):
                kernel32.GetTickCount64.restype = ctypes.c_ulonglong
                tick64 = int(kernel32.GetTickCount64())
                tick32 = tick64 & 0xFFFFFFFF
                elapsed_ms = (tick32 - int(lii.dwTime)) & 0xFFFFFFFF
                idle_sec = round(max(0.0, elapsed_ms / 1000.0), 2)

            app_name = exe_name[:-4] if exe_name.endswith(".exe") else (exe_name or "Windows Explorer")
            domain = ""
            clean_title = raw_title or app_name
            if enrich_browser and is_windows_browser_exe(exe_name) and raw_title:
                clean_title, domain = infer_windows_browser_context_from_title(raw_title)

            bundle_id = "io.hungdata.LifeAnalytics" if exe_name == "lifeanalytics.exe" else (exe_name or app_name)
            return NativeWindowsObservation(
                source="windows_native_app",
                os_platform="windows",
                supported_browsers_count=SUPPORTED_WINDOWS_BROWSERS_COUNT,
                hwnd=hwnd,
                pid=pid,
                app_name=app_name,
                app_category="",
                exe_name=exe_name,
                exe_path=exe_path,
                bundle_id=bundle_id,
                domain=domain,
                window_title=clean_title or app_name,
                url=f"https://{domain}" if domain and "/" not in domain else "",
                idle_seconds=idle_sec,
                is_audible=False,
                is_locked=exe_name in {"lockapp.exe", "logonui.exe"},
                uia_available=True,
                ax_trusted=True,
                automation_status="granted",
                timestamp=now_iso,
            )
        except Exception:  # noqa: BLE001
            pass

    # Real host process metadata on non-Windows hosts (strictly real runtime values, zero fake profiles)
    real_pid = os.getpid()
    real_exe = os.path.basename(sys.executable) or "python3"
    host_label = platform.node().strip() or platform.system() or "host"
    return NativeWindowsObservation(
        source="windows_native_app",
        os_platform="windows",
        supported_browsers_count=SUPPORTED_WINDOWS_BROWSERS_COUNT,
        hwnd=0,
        pid=real_pid,
        app_name=f"Python ({real_exe})",
        app_category="",
        exe_name=real_exe.lower(),
        exe_path=sys.executable,
        bundle_id=real_exe.lower(),
        domain="",
        window_title=f"{real_exe} on {host_label}",
        url="",
        idle_seconds=0.0,
        is_audible=False,
        is_locked=False,
        uia_available=False,
        ax_trusted=False,
        automation_status="host_non_win32",
        timestamp=now_iso,
    )


def collect_native_windows_observation(
    enrich_browser: bool = True,
    adapter: Any | None = None,
) -> NativeWindowsObservation:
    """
    Collect a `NativeWindowsObservation` via `desktop_agent.win32_telemetry` when available,
    falling back seamlessly to the built-in real Win32 / host collector.
    """
    telemetry_mod = _load_win32_telemetry_module()
    if telemetry_mod is not None and hasattr(telemetry_mod, "collect_windows_observation"):
        try:
            raw = telemetry_mod.collect_windows_observation(
                enrich_browser=enrich_browser,
                adapter=adapter,
            )
            exe_name = normalize_exe_name(getattr(raw, "exe_name", "") or "")
            app_name = str(getattr(raw, "app_name", "") or "").strip()
            if not app_name:
                app_name = exe_name[:-4] if exe_name.endswith(".exe") else (exe_name or "Windows Desktop")
            uia_ok = bool(getattr(raw, "uia_available", sys.platform == "win32"))
            auto_st = str(getattr(raw, "automation_status", "") or ("granted" if uia_ok else "fallback_title_only"))
            bundle_id = (
                "io.hungdata.LifeAnalytics"
                if exe_name == "lifeanalytics.exe"
                else (exe_name or app_name)
            )
            win_title = str(getattr(raw, "window_title", "") or "").strip() or app_name
            return NativeWindowsObservation(
                source="windows_native_app",
                os_platform="windows",
                supported_browsers_count=SUPPORTED_WINDOWS_BROWSERS_COUNT,
                hwnd=int(getattr(raw, "hwnd", 0) or 0),
                pid=int(getattr(raw, "pid", 0) or os.getpid()),
                app_name=app_name,
                app_category=str(getattr(raw, "app_category", "") or ""),
                exe_name=exe_name,
                exe_path=str(getattr(raw, "exe_path", "") or ""),
                bundle_id=bundle_id,
                domain=str(getattr(raw, "domain", "") or ""),
                window_title=win_title,
                url=str(getattr(raw, "url", "") or ""),
                idle_seconds=max(0.0, float(getattr(raw, "idle_seconds", 0.0) or 0.0)),
                is_audible=bool(getattr(raw, "is_audible", False)),
                is_locked=bool(getattr(raw, "is_locked", False)),
                uia_available=uia_ok,
                ax_trusted=uia_ok,
                automation_status=auto_st,
                timestamp=str(getattr(raw, "timestamp", "") or datetime.now(timezone.utc).isoformat()),
            )
        except Exception:  # noqa: BLE001
            pass

    if adapter is not None and callable(getattr(adapter, "collect_observation", None)):
        return adapter.collect_observation(enrich_browser=enrich_browser)

    return _builtin_win32_or_host_fallback_observation(enrich_browser=enrich_browser)


def redirect_distracting_browser_tab(
    exe_name: str,
    blocked_domain: str,
    dashboard_url: str,
    hwnd: int = 0,
    adapter: Any | None = None,
) -> bool:
    """Layer 1 Blocker: Redirect active browser tab via `win32_telemetry` UIA (never kills browser)."""
    if not is_windows_browser_exe(exe_name):
        return False
    telemetry_mod = _load_win32_telemetry_module()
    if telemetry_mod is not None and hasattr(telemetry_mod, "redirect_windows_browser_tab"):
        try:
            return bool(
                telemetry_mod.redirect_windows_browser_tab(
                    exe_name=exe_name,
                    blocked_domain=blocked_domain,
                    dashboard_url=dashboard_url,
                    hwnd=hwnd,
                    adapter=adapter,
                )
            )
        except Exception:  # noqa: BLE001
            return False
    if adapter is not None and callable(getattr(adapter, "redirect_browser_tab", None)):
        return bool(adapter.redirect_browser_tab(exe_name, blocked_domain, dashboard_url, hwnd))
    return False


def minimize_distracting_window(hwnd: int, adapter: Any | None = None) -> bool:
    """Layer 1 Blocker for native apps: Gently minimizes window (`SW_MINIMIZE`), NEVER terminates."""
    if hwnd <= 0:
        return False
    telemetry_mod = _load_win32_telemetry_module()
    if telemetry_mod is not None and hasattr(telemetry_mod, "minimize_windows_window"):
        try:
            return bool(telemetry_mod.minimize_windows_window(hwnd=hwnd, adapter=adapter))
        except Exception:  # noqa: BLE001
            pass
    if adapter is not None and callable(getattr(adapter, "minimize_window", None)):
        return bool(adapter.minimize_window(hwnd))
    if sys.platform == "win32":
        try:
            import ctypes

            SW_MINIMIZE = 6
            return bool(ctypes.windll.user32.ShowWindow(hwnd, SW_MINIMIZE))
        except Exception:  # noqa: BLE001
            return False
    return False


def restore_window_to_foreground(hwnd: int, adapter: Any | None = None) -> bool:
    """Restore `last_productive_hwnd` cleanly on `Quay về` / `Esc` without locking user input."""
    if hwnd <= 0:
        return False
    if adapter is not None and callable(getattr(adapter, "restore_window", None)):
        return bool(adapter.restore_window(hwnd))
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            if not user32.IsWindow(hwnd):
                return False
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            return bool(user32.SetForegroundWindow(hwnd))
        except Exception:  # noqa: BLE001
            return False
    return False


def default_urllib_json_client(
    method: str,
    url: str,
    headers: dict[str, str],
    body: dict[str, Any] | None,
    timeout_sec: float,
) -> tuple[int, dict[str, Any]]:
    """Zero-dependency HTTP JSON client using Python stdlib `urllib.request`."""
    req_headers = {"Accept": "application/json", **headers}
    raw_body: bytes | None = None
    if body is not None:
        raw_body = json.dumps(body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url=url, data=raw_body, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            status = int(resp.status)
            data = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(data) if data.strip() else {}
            return status, parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            err_body = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(err_body) if err_body.strip() else {}
        except Exception:  # noqa: BLE001
            parsed = {}
        return status, parsed if isinstance(parsed, dict) else {}
    except Exception:  # noqa: BLE001
        return 0, {}


def parse_lifeanalytics_deep_link(raw_url: str) -> dict[str, str] | None:
    """
    Parse a `lifeanalytics://...` callback URL from browser pairing.
    Validates optional `backend` and `dashboard` overrides so unsafe schemes are rejected.
    """
    clean = raw_url.strip().strip('"').strip("'")
    if not clean:
        return None
    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "lifeanalytics":
        return None

    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)

    def _first(*names: str) -> str:
        for nm in names:
            vals = qs.get(nm)
            if vals and vals[0].strip():
                return vals[0].strip()
        return ""

    out: dict[str, str] = {
        "action": (parsed.netloc or parsed.path.strip("/")).lower() or "pair",
    }
    token = _first("token", "device_token")
    api_key = _first("api_key")
    email = _first("email", "user_email")
    name = _first("name", "display_name", "user_display_name")
    user_id = _first("user_id")
    pair_code = _first("pair_code", "pair", "code")
    verifier = _first("verifier", "claim_verifier")
    backend = _first("backend", "backend_url")
    dashboard = _first("dashboard", "dashboard_url")

    if token:
        out["device_token"] = token
    if api_key:
        out["api_key"] = api_key
    if email:
        out["user_email"] = email
    if name:
        out["user_display_name"] = name
    if user_id:
        out["user_id"] = user_id
    if pair_code:
        out["pair_code"] = pair_code
    if verifier:
        out["claim_verifier"] = verifier
    if backend and is_safe_http_endpoint(backend):
        out["backend_url"] = backend
    if dashboard and is_safe_http_endpoint(dashboard):
        out["dashboard_url"] = dashboard

    return out


def apply_deep_link_to_config(raw_url: str, config: WindowsAppConfig) -> dict[str, Any]:
    """Persist a `lifeanalytics://` callback directly into `WindowsAppConfig`."""
    parsed = parse_lifeanalytics_deep_link(raw_url)
    if parsed is None:
        return {"ok": False, "reason": "invalid_scheme"}

    updates: dict[str, Any] = {}
    if parsed.get("backend_url"):
        updates["backend_url"] = parsed["backend_url"]
    if parsed.get("dashboard_url"):
        updates["dashboard_url"] = parsed["dashboard_url"]
    if parsed.get("device_token"):
        updates["device_token"] = parsed["device_token"]
        updates["api_key"] = parsed.get("api_key") or parsed["device_token"]
    elif parsed.get("api_key"):
        updates["api_key"] = parsed["api_key"]
    if parsed.get("user_email"):
        updates["user_email"] = parsed["user_email"]
    if parsed.get("user_display_name"):
        updates["user_display_name"] = parsed["user_display_name"]
    if parsed.get("user_id"):
        updates["user_id"] = parsed["user_id"]

    if updates:
        config.update(**updates)
    return {"ok": True, "paired": config.is_paired, "applied_fields": sorted(updates.keys())}


def generate_pkce_pair_credentials() -> tuple[str, str, str]:
    """Return `(friendly_8char_pair_code, pkce_claim_verifier, sha256_hex_claim_challenge)`."""
    code = "".join(secrets.choice(_FRIENDLY_PAIR_ALPHABET) for _ in range(8))
    verifier = secrets.token_urlsafe(32).rstrip("=")
    challenge = hashlib.sha256(verifier.encode("utf-8")).hexdigest()
    return code, verifier, challenge


class WindowsAgentViewModel:
    """
    Observable Windows Native Tray ViewModel driving:
    - Google PKCE browser pairing (`/api/v1/auth/pair-sessions/*` + `lifeanalytics://` callback)
    - 2.0s local telemetry & 5.0s cloud (`2.0s` localhost) `POST /api/v1/live/heartbeat`
    - Remote `pending_prompt` handling (`ms-settings:privacy`)
    - FocusTime `/api/v1/focustime/start` & `/stop` + OpenAI live nudge refresh
    - 0.6s 2-layer Hyper-Focus guard with `last_productive_hwnd` restore & 5.0s grace cooldown.
    """

    CATEGORY_VI: dict[str, str] = {
        "Coding": "Lập trình",
        "Education": "Học tập",
        "Productivity": "Hiệu suất",
        "Communication": "Giao tiếp",
        "Neutral": "Trung tính",
        "Social Media": "Mạng xã hội",
        "Entertainment": "Giải trí",
        "Personal": "Cá nhân",
        "Other": "Khác",
    }

    PACE_VI: dict[str, str] = {
        "Goal met!": "Đạt mục tiêu ngày",
        "On pace": "Đúng tiến độ",
        "Tight pace": "Cần tăng nhịp",
    }

    def __init__(
        self,
        config: WindowsAppConfig | None = None,
        http_client: Callable[
            [str, str, dict[str, str], dict[str, Any] | None, float],
            tuple[int, dict[str, Any]],
        ]
        | None = None,
        telemetry_adapter: Any | None = None,
        browser_opener: Callable[[str], Any] | None = None,
        settings_opener: Callable[[str], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config or WindowsAppConfig()
        self.http_client = http_client or default_urllib_json_client
        self.telemetry_adapter = telemetry_adapter
        self.browser_opener = browser_opener or webbrowser.open
        self._settings_opener = settings_opener
        self._clock = clock

        self.backend_online: bool = False
        self.uia_available: bool = sys.platform == "win32"
        self.ax_trusted: bool = self.uia_available
        self.automation_status: str = "granted" if self.uia_available else "needs_consent"
        self.live_is_idle: bool = False
        self.live_app: str = "Đang nhận diện cửa sổ..."
        self.live_domain: str = ""
        self.live_category: str = "Neutral"
        self.live_level: int = 0
        self.live_streak_sec: float = 0.0
        self.pulse_score: float = 0.0
        self.focus_work_sec: float = 0.0
        self.goal_hours: float = self.config.goal_hours
        self.goal_pace_message: str = "On pace"
        self.distraction_shifts_per_hr: float = 0.0
        self.comm_shifts_per_hr: float = 0.0
        self.focus_sessions_completed: int = 0

        self.focus_time_active: bool = False
        self.focus_time_remaining_sec: int = 0
        self.active_block_level: int = self.config.focus_block_level
        self.blocked_attempts: int = 0
        self.server_blocked_domains: list[str] = list(WindowsHyperFocusRules.LEVEL1_DOMAINS)
        self.server_blocked_apps: list[str] = [
            "Steam",
            "Epic Games Launcher",
            "Riot Client",
            "League of Legends",
            "Valorant",
            "Roblox",
            "Genshin Impact",
            "Counter-Strike 2",
            "Minecraft",
            "Netflix",
            "TikTok",
        ]
        self.dynamic_blocked_targets: set[str] = set()
        self._last_synced_domain = ""
        self.snoozed_until: dict[str, float] = {}  # server "open for 2 minutes" targets, on the local clock
        self.selected_minutes: int = self.config.focus_minutes
        self.selected_block_level: int = self.config.focus_block_level
        self.paused_until_mono: float | None = None

        self.ai_headline: str = "Sẵn sàng ghi nhận nhịp tập trung thực tế"
        self.ai_suggestion: str = (
            "Mở trình soạn thảo mã hoặc tài liệu học tập trên Windows để nhận gợi ý hành động tự động."
        )
        self.ai_provider: str = "rule_fallback"

        self.is_authenticated: bool = self.config.is_paired
        self.account_email: str = self.config.user_email
        self.account_name: str = self.config.user_display_name
        self.is_pairing_in_progress: bool = False
        self.active_pair_code: str = ""
        self.active_claim_verifier: str = ""
        self.active_claim_challenge: str = ""
        self.active_pair_session_id: str = ""
        self.pairing_status_text: str = ""
        self.auth_unauthorized: bool = False
        self.pair_poll_ticks: int = 0

        self.last_productive_hwnd: int = 0
        self.last_productive_app_name: str = ""
        self.last_blocked_target: str = ""
        self.last_offending_exe: str = ""
        self.last_offending_hwnd: int = 0
        self.shield_visible: bool = False
        self.opened_privacy_uris: list[str] = []

        self.grace_cooldown = GraceCooldownGate(clock=clock)
        self._guard_lock = threading.Lock()
        self._last_cloud_heartbeat_mono: float = -1e9
        self._last_auto_settings_open_mono: float = -1e9

        # UI callbacks wired by `tray_and_ui.py`
        self.on_status_update: Callable[[str], None] | None = None
        self.on_ui_refresh: Callable[[], None] | None = None
        self.on_present_shield: Callable[[str, str, int], None] | None = None
        self.on_dismiss_shield: Callable[[], None] | None = None

    @property
    def backend_url(self) -> str:
        return self.config.backend_url

    @property
    def dashboard_url(self) -> str:
        return self.config.dashboard_url

    @property
    def local_telemetry_interval_sec(self) -> float:
        return 2.0

    @property
    def heartbeat_interval_sec(self) -> float:
        return 5.0 if self.backend_url.lower().startswith("https://") else 2.0

    @property
    def hyperfocus_guard_interval_sec(self) -> float:
        return 0.6

    @property
    def is_paused(self) -> bool:
        return self.paused_until_mono is not None and self._clock() < self.paused_until_mono

    @property
    def automation_granted(self) -> bool:
        return self.automation_status in {"granted", "granted_or_idle", "uia_ready"}

    @property
    def localized_ai_provider(self) -> str:
        return (
            "Gợi ý trực tiếp từ OpenAI"
            if self.ai_provider.lower().startswith("openai")
            else "Ghi chú nhịp làm việc"
        )

    def localized_category(self, raw: str) -> str:
        clean = raw.strip()
        return self.CATEGORY_VI.get(clean, clean or "Trung tính")

    def localized_pace(self, raw: str | None = None) -> str:
        msg = raw if raw is not None else self.goal_pace_message
        if not self.backend_online and self.focus_work_sec <= 0:
            return "Chờ máy chủ"
        return self.PACE_VI.get(msg, msg)

    @staticmethod
    def format_hms(seconds: float) -> str:
        s = max(0, int(round(seconds)))
        h = s // 3600
        m = (s % 3600) // 60
        r = s % 60
        return f"{h:02d}:{m:02d}:{r:02d}" if h > 0 else f"{m:02d}:{r:02d}"

    @staticmethod
    def format_minutes_summary(seconds: float) -> str:
        total_min = int(round(seconds / 60.0))
        if seconds > 0 and total_min == 0:
            return f"{int(round(seconds))}s"
        h = total_min // 60
        m = total_min % 60
        return f"{h}h {m}m" if h > 0 else f"{m}m"

    @staticmethod
    def formatted_pair_code(code: str) -> str:
        clean = code.strip().upper().replace("-", "")
        if len(clean) == 8:
            return f"{clean[:4]}-{clean[4:]}"
        return clean

    def tray_tooltip_text(self) -> str:
        if not self.is_authenticated:
            return "LifeAnalytics · Chưa đăng nhập"
        if self.is_paused:
            return "LifeAnalytics · Đang tạm dừng"
        if self.focus_time_active and self.focus_time_remaining_sec > 0:
            return f"LifeAnalytics · Hyper Focus {self.format_hms(self.focus_time_remaining_sec)}"
        if self.backend_online and self.focus_work_sec >= 60:
            return f"LifeAnalytics · Tập trung {self.format_minutes_summary(self.focus_work_sec)}"
        return "LifeAnalytics · Đang bảo vệ nhịp làm việc"

    def _notify_ui(self) -> None:
        if self.on_status_update is not None:
            self.on_status_update(self.tray_tooltip_text())
        if self.on_ui_refresh is not None:
            self.on_ui_refresh()

    def default_device_name(self) -> str:
        host = (platform.node() or os.environ.get("COMPUTERNAME", "") or "PC").strip()
        return f"{host} (Windows)" if host else "LifeAnalytics Windows"

    def apply_local_observation_fallback(self, snap: NativeWindowsObservation) -> None:
        """Instant <0.1ms local classification when cloud status hasn't arrived yet."""
        self.live_is_idle = snap.idle_seconds >= 120.0 or snap.is_locked
        self.live_app = snap.app_name or "Màn hình chính Windows"
        self.live_domain = snap.domain

        app_l = snap.app_name.lower()
        exe_l = snap.exe_name.lower()
        dom_l = snap.domain.lower()
        cat_l = snap.app_category.lower()
        combined = f"{app_l} {exe_l} {dom_l} {snap.window_title.lower()}"

        if not is_windows_browser_exe(exe_l) and ("game" in cat_l or "entertainment" in cat_l):
            self.live_level = -2
            self.live_category = "Entertainment"
        elif any(
            dom_l == d or dom_l.endswith(f".{d}")
            for d in (
                "facebook.com",
                "fb.com",
                "fb.watch",
                "fb.gg",
                "tiktok.com",
                "instagram.com",
                "threads.net",
                "reddit.com",
                "x.com",
                "twitter.com",
            )
            if dom_l
        ):
            self.live_level = -2
            self.live_category = "Social Media"
        elif any(
            m in combined or m in snap.url.lower()
            for m in ("netflix", "twitch.tv", "chess.com", "lichess.org", "youtube.com/shorts", "gaming.youtube.com", "steam", "valorant")
        ):
            self.live_level = -2
            self.live_category = "Entertainment"
        elif is_mixed_youtube_host(dom_l):
            yt_study = (
                "lecture",
                "bài giảng",
                "giáo trình",
                "khóa học",
                "lập trình",
                "python",
                "algorithm",
                "thuật toán",
                "calculus",
                "giải tích",
                "linear algebra",
                "ielts",
                "toeic",
                "jlpt",
                "tutorial",
                "course",
                "ôn thi",
                "giải đề",
            )
            yt_game = (
                "valorant",
                "league of legends",
                "liên minh",
                "liên quân",
                "minecraft",
                "roblox",
                "genshin",
                "gameplay",
                "stream game",
                "mixigaming",
                "official mv",
                "review phim",
                "phim hài",
                "#shorts",
            )
            if any(g in combined for g in yt_game) and not any(s in combined for s in yt_study):
                self.live_level = -2
                self.live_category = "Entertainment"
            elif any(s in combined for s in yt_study):
                self.live_level = 2
                self.live_category = "Education"
            else:
                self.live_level = 0
                self.live_category = "Neutral"
        elif any(m in combined for m in ("zalo", "messenger", "telegram", "discord", "whatsapp", "ms-teams")):
            self.live_level = -1
            self.live_category = "Communication"
        elif (
            "developer" in cat_l
            or any(
                m in combined
                for m in (
                    "visual studio",
                    "code",
                    "cursor",
                    "windsurf",
                    "devenv",
                    "pycharm",
                    "intellij",
                    "windowsterminal",
                    "powershell",
                    "pwsh",
                    "wsl",
                    "github.com",
                    "gitlab.com",
                    "leetcode.com",
                )
            )
        ):
            self.live_level = 2
            self.live_category = "Coding"
        elif any(m in combined for m in ("coursera.org", "edx.org", "udemy.com", "kaggle.com", "arxiv.org")):
            self.live_level = 2
            self.live_category = "Education"
        elif (
            "productivity" in cat_l
            or any(
                m in combined
                for m in (
                    "winword",
                    "word",
                    "excel",
                    "powerpnt",
                    "onenote",
                    "outlook",
                    "notion",
                    "obsidian",
                    "docs.google.com",
                    "lifeanalytics",
                )
            )
        ):
            self.live_level = 1
            self.live_category = "Productivity"
        else:
            self.live_level = 0
            self.live_category = "Neutral"

    # ------------------------------------------------------------------ Google PKCE Pairing & Deep Links
    def begin_google_browser_pairing(self, open_browser: bool = True) -> dict[str, str]:
        """
        Initiate Google PKCE browser pairing:
        1. Registers `pair_code` + `claim_challenge` (`SHA-256(claim_verifier)`) with `/api/v1/auth/pair-sessions/init`
           (with transparent fallback to `/api/v1/auth/pair-sessions/start` if a custom server exposes `/start`).
        2. Opens browser to `{dashboard_url}/?pair={code}&ch={challenge}&device={device}&os=windows`.
        """
        reuse = bool(
            self.is_pairing_in_progress
            and self.active_pair_code
            and self.active_claim_verifier
            and self.active_claim_challenge
        )
        if reuse:
            code = self.active_pair_code
            verifier = self.active_claim_verifier
            challenge = self.active_claim_challenge
        else:
            code, verifier, challenge = generate_pkce_pair_credentials()

        device_name = self.default_device_name()
        self.active_pair_code = code
        self.active_claim_verifier = verifier
        self.active_claim_challenge = challenge
        self.is_pairing_in_progress = True
        self.pair_poll_ticks = 0
        self.pairing_status_text = "Đang chờ bạn xác nhận Google trên trình duyệt..."

        init_payload = {
            "pair_code": code,
            "claim_challenge": challenge,
            "device_name": device_name,
            "os_platform": "windows",
        }
        status_code, resp = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/auth/pair-sessions/init",
            {},
            init_payload,
            8.0,
        )
        browser_url = ""
        if status_code == 404:
            # Support `/start` -> `/status` -> `/exchange` style servers seamlessly
            st2, resp2 = self.http_client(
                "POST",
                f"{self.backend_url}/api/v1/auth/pair-sessions/start",
                {},
                init_payload,
                8.0,
            )
            if st2 in (200, 201):
                resp = resp2
                if isinstance(resp.get("pair_code"), str) and resp["pair_code"].strip():
                    self.active_pair_code = resp["pair_code"].strip()
                    code = self.active_pair_code
                if isinstance(resp.get("session_id"), str):
                    self.active_pair_session_id = resp["session_id"].strip()
                if isinstance(resp.get("auth_url"), str) and is_safe_http_endpoint(resp["auth_url"]):
                    browser_url = resp["auth_url"].strip()

        if not browser_url:
            query = urllib.parse.urlencode(
                {
                    "pair": code,
                    "ch": challenge,
                    "device": device_name,
                    "os": "windows",
                }
            )
            sep = "&" if "?" in self.dashboard_url else "?"
            browser_url = f"{self.dashboard_url}{sep}{query}"

        if open_browser:
            try:
                self.browser_opener(browser_url)
            except Exception:  # noqa: BLE001
                pass

        self._notify_ui()
        return {
            "pair_code": code,
            "claim_challenge": challenge,
            "browser_url": browser_url,
            "device_name": device_name,
        }

    def poll_pair_session_once(self) -> str:
        """
        Poll PKCE claim endpoint once (`/api/v1/auth/pair-sessions/claim`, with fallback to
        `/status` -> `/exchange`). Returns `"approved"`, `"pending"`, `"expired"`, or `"idle"`.
        """
        if not self.is_pairing_in_progress or not self.active_pair_code or not self.active_claim_verifier:
            return "idle"

        self.pair_poll_ticks += 1
        if self.pair_poll_ticks > 300:
            self.stop_pairing()
            self.pairing_status_text = "Hết thời gian chờ (10 phút). Bấm 'Đăng nhập bằng Google' để thử lại."
            self._notify_ui()
            return "expired"

        if self.pair_poll_ticks % 6 == 0:
            self.http_client(
                "POST",
                f"{self.backend_url}/api/v1/auth/pair-sessions/init",
                {},
                {
                    "pair_code": self.active_pair_code,
                    "claim_challenge": self.active_claim_challenge,
                    "device_name": self.default_device_name(),
                },
                5.0,
            )

        status_code, data = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/auth/pair-sessions/claim",
            {},
            {
                "pair_code": self.active_pair_code,
                "claim_verifier": self.active_claim_verifier,
            },
            5.0,
        )

        if status_code == 404:
            # Fallback for `/status` -> `/exchange` flow
            sid = self.active_pair_session_id or self.active_pair_code
            st_code, st_data = self.http_client(
                "GET",
                f"{self.backend_url}/api/v1/auth/pair-sessions/status?pair_code={urllib.parse.quote(sid)}",
                {},
                None,
                5.0,
            )
            if st_code == 410:
                status_code = 410
            elif st_code == 200 and st_data.get("status") in {"approved", "ready"}:
                ex_code, ex_data = self.http_client(
                    "POST",
                    f"{self.backend_url}/api/v1/auth/pair-sessions/exchange",
                    {},
                    {
                        "pair_code": self.active_pair_code,
                        "session_id": sid,
                        "claim_verifier": self.active_claim_verifier,
                    },
                    5.0,
                )
                status_code, data = ex_code, ex_data
            else:
                return "pending"

        if status_code == 410:
            self.stop_pairing()
            self.pairing_status_text = "Mã ghép nối đã hết hạn. Bấm nút bên trên để tạo lại."
            self._notify_ui()
            return "expired"

        st_val = str(data.get("status", "")).lower()
        raw_tok = str(data.get("device_token") or data.get("token") or "").strip()
        if status_code == 200 and (st_val == "approved" or raw_tok) and raw_tok:
            email = str(data.get("email", "") or "").strip()
            name = str(data.get("display_name", "") or "").strip()
            uid = str(data.get("user_id", "") or self.config.user_id).strip()
            self.config.update(
                device_token=raw_tok,
                api_key=raw_tok,
                user_id=uid or "local_user",
                user_email=email,
                user_display_name=name,
            )
            self.complete_pairing(email_hint=email, name_hint=name)
            return "approved"

        return "pending"

    def complete_pairing(self, email_hint: str = "", name_hint: str = "") -> None:
        self.stop_pairing()
        if email_hint:
            self.account_email = email_hint
        else:
            self.account_email = self.config.user_email
        if name_hint:
            self.account_name = name_hint
        else:
            self.account_name = self.config.user_display_name
        self.is_authenticated = self.config.is_paired or True
        self.auth_unauthorized = False
        self.pairing_status_text = ""
        self._notify_ui()
        self.tick_heartbeat(force_cloud=True)

    def handle_deep_link_url(self, raw_url: str) -> bool:
        """Handle incoming `lifeanalytics://` callback delivered via CLI or Single-Instance IPC."""
        parsed = parse_lifeanalytics_deep_link(raw_url)
        if parsed is None:
            return False

        res = apply_deep_link_to_config(raw_url, self.config)
        if not res.get("ok"):
            return False

        # If callback supplied a pair_code + verifier instead of a pre-minted device_token, claim it
        if not self.config.is_paired and parsed.get("pair_code"):
            self.active_pair_code = parsed["pair_code"]
            if parsed.get("claim_verifier"):
                self.active_claim_verifier = parsed["claim_verifier"]
            if self.active_claim_verifier:
                self.is_pairing_in_progress = True
                self.poll_pair_session_once()
                return self.is_authenticated

        if self.config.is_paired:
            self.complete_pairing(
                email_hint=parsed.get("user_email", ""),
                name_hint=parsed.get("user_display_name", ""),
            )
            return True

        self.tick_heartbeat(force_cloud=True)
        return True

    def stop_pairing(self) -> None:
        self.is_pairing_in_progress = False

    def sign_out_and_reset_account(self) -> None:
        self.stop_pairing()
        self.config.clear_auth()
        self.is_authenticated = False
        self.auth_unauthorized = False
        self.backend_online = False
        self.focus_time_active = False
        self.account_email = ""
        self.account_name = ""
        self.active_pair_code = ""
        self.active_claim_verifier = ""
        self.active_claim_challenge = ""
        self._dismiss_shield_internal()
        self._notify_ui()

    # ------------------------------------------------------------------ Permissions (`ms-settings:privacy-appdiagnostics`)
    def open_windows_privacy_settings(
        self,
        uri: str = WINDOWS_PRIVACY_APPDIAGNOSTICS_URI,
        *,
        from_server_prompt: bool = False,
    ) -> bool:
        """Open a direct Windows 10/11 Settings toggle page (App diagnostics / Taskbar / Startup)."""
        clean_uri = (uri or WINDOWS_PRIVACY_APPDIAGNOSTICS_URI).strip()
        if not clean_uri.lower().startswith("ms-settings:"):
            clean_uri = WINDOWS_PRIVACY_APPDIAGNOSTICS_URI
        if from_server_prompt:
            now_m = self._clock()
            if (now_m - self._last_auto_settings_open_mono) < 3.0:
                return False
            self._last_auto_settings_open_mono = now_m
        self.opened_privacy_uris.append(clean_uri)
        if self._settings_opener is not None:
            return bool(self._settings_opener(clean_uri))
        if sys.platform == "win32":
            for candidate in (clean_uri, WINDOWS_PRIVACY_ROOT_URI):
                try:
                    os.startfile(candidate)  # type: ignore[attr-defined]
                    return True
                except OSError:
                    try:
                        subprocess.Popen(["explorer.exe", candidate])
                        return True
                    except OSError:
                        continue
            return False
        return False

    def open_windows_taskbar_settings(self) -> bool:
        return self.open_windows_privacy_settings(WINDOWS_TASKBAR_SETTINGS_URI)

    def open_windows_startup_settings(self) -> bool:
        return self.open_windows_privacy_settings(WINDOWS_STARTUP_APPS_URI)

    @staticmethod
    def is_running_as_admin() -> bool:
        if sys.platform != "win32":
            return False
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def relaunch_elevated_uac() -> bool:
        """Trigger native Windows 1-click UAC elevation dialog (`ShellExecuteW runas`)."""
        if sys.platform != "win32":
            return False
        try:
            import ctypes
            from ctypes import wintypes

            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.argtypes = [
                wintypes.HWND,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                ctypes.c_int,
            ]
            shell32.ShellExecuteW.restype = wintypes.HINSTANCE
            exe = sys.executable
            params = "" if getattr(sys, "frozen", False) else "-m windows_app"
            res = shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
            return int(res or 0) > 32
        except Exception:  # noqa: BLE001
            return False

    def _auto_register_zero_uac_capabilities(self) -> None:
        if sys.platform != "win32":
            return
        try:
            from pathlib import Path
            from windows_app.registry_and_startup import enable_autostart, register_uri_protocol

            exe_dir = Path(sys.executable).resolve().parent
            icon_cand = exe_dir / "AppIcon.ico"
            register_uri_protocol(icon_path=icon_cand if icon_cand.exists() else None)
            if not self.config.autostart_enabled:
                enable_autostart()
                self.config.update(autostart_enabled=True)
        except Exception:  # noqa: BLE001
            pass

    def request_permissions_now(
        self,
        target_uri: str = WINDOWS_PRIVACY_APPDIAGNOSTICS_URI,
        open_settings: bool = True,
    ) -> bool:
        self._auto_register_zero_uac_capabilities()
        self.tick_local_telemetry()
        opened = self.open_windows_privacy_settings(target_uri) if open_settings else True
        self._notify_ui()
        if self.is_authenticated:
            self.tick_heartbeat(force_cloud=True)
        return opened

    # ------------------------------------------------------------------ 2.0s Local / 5.0s Cloud Heartbeat
    def _track_productive_window_if_safe(self, obs: NativeWindowsObservation) -> None:
        if obs.hwnd <= 0 or obs.bundle_id == "io.hungdata.LifeAnalytics" or obs.exe_name == "lifeanalytics.exe":
            return
        matched = WindowsHyperFocusRules.match_blocked_target(
            obs,
            block_level=max(1, self.active_block_level),
            extra_domains=self.server_blocked_domains,
            extra_apps=self.server_blocked_apps,
            dynamic_targets=self.dynamic_blocked_targets,
            dashboard_host=self.config.dashboard_host,
            safe_return_host=self.config.safe_return_host,
        )
        if matched is None:
            self.last_productive_hwnd = obs.hwnd
            self.last_productive_app_name = obs.app_name

    def tick_local_telemetry(self) -> NativeWindowsObservation:
        """2.0s local observation probe updating permissions, productive HWND, and offline UI fallback."""
        obs = collect_native_windows_observation(enrich_browser=True, adapter=self.telemetry_adapter)
        self.uia_available = obs.uia_available
        self.ax_trusted = obs.ax_trusted
        self.automation_status = obs.automation_status
        self._track_productive_window_if_safe(obs)
        if not self.backend_online:
            self.apply_local_observation_fallback(obs)
        return obs

    def tick_heartbeat(self, force_cloud: bool = False) -> NativeWindowsObservation | None:
        """
        Capture local Windows telemetry (every 2.0s) and stream `POST /api/v1/live/heartbeat`
        at 5.0s cadence on HTTPS cloud (or 2.0s on localhost).
        """
        if not self.is_authenticated or self.is_paused:
            self._notify_ui()
            return None

        obs = self.tick_local_telemetry()
        now_m = self._clock()
        # An exception pass is granted on the shield page: sync every tick there so it applies quickly.
        # Same for a site just opened during Hyper Focus, so the server's AI verdict arrives sooner.
        new_site = self.focus_time_active and bool(obs.domain) and obs.domain != self._last_synced_domain
        force_cloud = force_cloud or new_site or "focustime_blocked=1" in obs.url
        if not force_cloud and (now_m - self._last_cloud_heartbeat_mono) < (self.heartbeat_interval_sec - 0.05):
            self._notify_ui()
            return obs

        self._last_cloud_heartbeat_mono = now_m
        self._last_synced_domain = obs.domain
        headers = self.config.auth_headers()
        hb_status, hb_json = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/live/heartbeat",
            headers,
            obs.to_heartbeat_payload(user_id=self.config.user_id),
            4.0,
        )

        if hb_status == 401:
            self.backend_online = False
            self.auth_unauthorized = True
            self.apply_local_observation_fallback(obs)
            self._notify_ui()
            return obs

        if hb_status == 200:
            if hb_json.get("trigger_permission_prompt") is True:
                target_uri = str(hb_json.get("permission_settings_uri") or "").strip() or WINDOWS_PRIVACY_APPDIAGNOSTICS_URI
                self.open_windows_privacy_settings(target_uri, from_server_prompt=True)

            ft_resp = hb_json.get("focustime")
            if isinstance(ft_resp, dict) and ft_resp.get("should_block") is True:
                self._handle_server_should_block(obs, ft_resp=ft_resp)

        self.fetch_live_status(fallback_obs=obs)
        return obs

    def _handle_server_should_block(
        self,
        obs: NativeWindowsObservation,
        ft_resp: dict[str, Any] | None = None,
    ) -> None:
        if obs.bundle_id == "io.hungdata.LifeAnalytics" or obs.exe_name == "lifeanalytics.exe":
            return
        raw_base = (obs.domain or obs.app_name).strip()
        if not raw_base or is_safe_search_or_shield_domain(
            obs.domain or raw_base.lower(),
            url=obs.url,
            dashboard_host=self.config.dashboard_host,
            safe_return_host=self.config.safe_return_host,
        ):
            return

        ft_meta = ft_resp or {}
        srv_target = str(ft_meta.get("blocked_target") or "").strip()
        srv_dyn_key = str(ft_meta.get("dynamic_block_key") or "").strip().lower()
        has_per_link_engine = bool(srv_target or srv_dyn_key)

        if is_mixed_youtube_host(obs.domain):
            vid = extract_youtube_video_id(obs.url)
            title_low = (obs.window_title or "").strip().lower()
            yt_study = (
                "lộ trình", "toán", "giải tích", "đại số", "rời rạc", "xác suất", "thống kê",
                "vật lý", "hóa học", "sinh học", "lập trình", "thuật toán", "python", "java",
                "javascript", "bài giảng", "giáo trình", "khóa học", "ôn thi", "giải đề",
                "ielts", "toeic", "jlpt", "lecture", "tutorial", "course", "study with me",
                "pomodoro", "drone", "arduino", "unity",
            )
            yt_game = (
                "valorant", "league of legends", "liên minh", "liên quân", "minecraft", "roblox",
                "genshin", "gameplay", "stream game", "trực tiếp game", "mixigaming", "official mv",
                "review phim", "phim hài", "#shorts",
            )
            is_nav = not vid and title_low in {"", "youtube", "trang chủ", "home"}
            has_study = any(s in title_low for s in yt_study)
            has_game = any(g in title_low for g in yt_game)
            if is_nav or (has_study and not has_game):
                return
            if not has_per_link_engine and not has_game:
                return
            target = srv_target or (f"youtube.com/watch?v={vid}" if vid else "YouTube (Game / Giải trí)")
            if srv_dyn_key:
                dyn_key = srv_dyn_key
            elif vid:
                dyn_key = f"yt:v:{vid.lower()}"
            else:
                clean_t = (obs.window_title or "").strip().lower()
                dyn_key = f"yt:t:{clean_t}" if (clean_t and clean_t != "youtube") else ""
        else:
            target = srv_target or raw_base
            dyn_key = raw_base.lower()

        if dyn_key and not is_mixed_youtube_host(dyn_key):
            self.dynamic_blocked_targets.add(dyn_key)
        if self.focus_time_active and not self.is_paused and not self.grace_cooldown.is_active():
            self._enforce_block_on_observation(obs, matched_target=target, notify_server=False)

    def fetch_live_status(self, fallback_obs: NativeWindowsObservation | None = None) -> bool:
        uid_q = urllib.parse.quote(self.config.user_id)
        url = f"{self.backend_url}/api/v1/live/status?user_id={uid_q}&goal_hours={self.goal_hours}"
        st_code, root = self.http_client("GET", url, self.config.auth_headers(), None, 4.0)
        if st_code != 200 or not root:
            self.backend_online = False
            if st_code == 401:
                self.auth_unauthorized = True
            if fallback_obs is not None:
                self.apply_local_observation_fallback(fallback_obs)
            self._notify_ui()
            return False

        was_active = self.focus_time_active
        self.backend_online = True
        self.auth_unauthorized = False

        cur = root.get("current_activity") if isinstance(root.get("current_activity"), dict) else {}
        today = root.get("today") if isinstance(root.get("today"), dict) else {}
        ft = root.get("focustime") if isinstance(root.get("focustime"), dict) else {}
        nudge = root.get("live_ai_suggestion") if isinstance(root.get("live_ai_suggestion"), dict) else {}
        perms = root.get("permissions") if isinstance(root.get("permissions"), dict) else {}

        if perms.get("pending_prompt") is True:
            target_uri = str(perms.get("settings_uri") or "").strip() or WINDOWS_PRIVACY_APPDIAGNOSTICS_URI
            self.open_windows_privacy_settings(target_uri, from_server_prompt=True)

        srv_app = str(cur.get("app_name", "") or "").strip()
        if cur.get("is_tracking") and srv_app:
            self.live_is_idle = bool(cur.get("is_idle", False))
            self.live_app = srv_app
            self.live_domain = str(cur.get("domain", "") or "")
            self.live_category = str(cur.get("category", "Neutral") or "Neutral")
            self.live_level = int(cur.get("productivity_level", 0) or 0)
            self.live_streak_sec = float(cur.get("streak_sec", 0.0) or 0.0)
        elif fallback_obs is not None:
            self.apply_local_observation_fallback(fallback_obs)

        self.pulse_score = float(today.get("productivity_pulse", 0.0) or 0.0)
        self.focus_work_sec = float(today.get("focus_work_sec", 0.0) or 0.0)
        self.goal_pace_message = str(today.get("goal_pace_message", "On pace") or "On pace")
        self.distraction_shifts_per_hr = float(today.get("distraction_shifts_per_hour", 0.0) or 0.0)
        self.comm_shifts_per_hr = float(today.get("comm_shifts_per_hour", 0.0) or 0.0)
        self.focus_sessions_completed = int(today.get("focus_sessions_completed", 0) or 0)

        self.focus_time_active = bool(ft.get("is_active", False))
        self.focus_time_remaining_sec = int(ft.get("remaining_sec", 0) or 0)
        self.active_block_level = int(ft.get("block_level", 1) or 1)
        if self.focus_time_active:
            self.selected_block_level = self.active_block_level
            srv_min = int(ft.get("target_minutes", self.selected_minutes) or self.selected_minutes)
            if srv_min in {15, 30, 50}:
                self.selected_minutes = srv_min
        if isinstance(ft.get("blocked_attempts"), int):
            self.blocked_attempts = max(self.blocked_attempts, int(ft["blocked_attempts"]))
        if isinstance(ft.get("blocked_domains"), list) and ft["blocked_domains"]:
            self.server_blocked_domains = [str(x) for x in ft["blocked_domains"] if str(x).strip()]
        if isinstance(ft.get("blocked_apps"), list) and ft["blocked_apps"]:
            self.server_blocked_apps = [str(x) for x in ft["blocked_apps"] if str(x).strip()]
        snoozed = ft.get("snoozed_targets")
        now_m = self._clock()
        self.snoozed_until = (
            {str(k).lower(): now_m + float(v) for k, v in snoozed.items()} if isinstance(snoozed, dict) else {}
        )

        if was_active and not self.focus_time_active:
            self.dynamic_blocked_targets.clear()
            self._dismiss_shield_internal()

        if nudge.get("headline"):
            self.ai_headline = str(nudge["headline"])
        if nudge.get("suggestion"):
            self.ai_suggestion = str(nudge["suggestion"])
        if nudge.get("provider"):
            self.ai_provider = str(nudge["provider"])

        self._notify_ui()
        return True

    # ------------------------------------------------------------------ FocusTime & AI Controls
    def start_focus_time(self, minutes: int | None = None, block_level: int | None = None) -> bool:
        target_min = int(minutes if minutes is not None else self.selected_minutes)
        target_lvl = int(block_level if block_level is not None else self.selected_block_level)
        self.selected_minutes = target_min
        self.selected_block_level = target_lvl
        self.config.update(focus_minutes=target_min, focus_block_level=target_lvl)

        # Optimistic instant local activation
        self.focus_time_active = True
        self.focus_time_remaining_sec = target_min * 60
        self.active_block_level = target_lvl
        self._notify_ui()

        st_code, _ = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/focustime/start",
            self.config.auth_headers(),
            {
                "user_id": self.config.user_id,
                "target_minutes": target_min,
                "block_level": target_lvl,
            },
            4.0,
        )
        if st_code == 200:
            self.fetch_live_status()
        return st_code == 200

    def stop_focus_time_now(self) -> bool:
        self.focus_time_active = False
        self.focus_time_remaining_sec = 0
        self.dynamic_blocked_targets.clear()
        self._dismiss_shield_internal()
        self._notify_ui()

        st_code, _ = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/focustime/stop",
            self.config.auth_headers(),
            {"user_id": self.config.user_id},
            4.0,
        )
        if st_code == 200:
            self.fetch_live_status()
        return st_code == 200

    def toggle_focus_time(self) -> bool:
        if self.focus_time_active:
            return self.stop_focus_time_now()
        return self.start_focus_time()

    def toggle_pause_15_min(self) -> None:
        if self.is_paused:
            self.paused_until_mono = None
        else:
            self.paused_until_mono = self._clock() + (15.0 * 60.0)
            self._dismiss_shield_internal()
        self._notify_ui()

    def refresh_ai_suggestion_now(self) -> bool:
        st_code, root = self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/ai/refresh-live-suggestion",
            self.config.auth_headers(),
            {"user_id": self.config.user_id, "goal_hours": self.goal_hours},
            8.0,
        )
        if st_code == 200 and isinstance(root.get("live_ai_suggestion"), dict):
            nudge = root["live_ai_suggestion"]
            if nudge.get("headline"):
                self.ai_headline = str(nudge["headline"])
            if nudge.get("suggestion"):
                self.ai_suggestion = str(nudge["suggestion"])
            if nudge.get("provider"):
                self.ai_provider = str(nudge["provider"])
            self._notify_ui()
            return True
        return False

    def record_blocked_attempt_on_server(self, target: str) -> None:
        self.http_client(
            "POST",
            f"{self.backend_url}/api/v1/focustime/record-block",
            self.config.auth_headers(),
            {"user_id": self.config.user_id, "blocked_target": target},
            3.0,
        )

    # ------------------------------------------------------------------ 0.6s 2-Layer Hyper-Focus Guard
    def mark_shield_grace_cooldown(self, seconds: float = 5.0) -> None:
        self.grace_cooldown.mark(seconds=seconds)

    def _present_shield_internal(self, blocked_target: str, offending_exe: str, offending_hwnd: int) -> None:
        self.shield_visible = True
        self.last_blocked_target = blocked_target
        self.last_offending_exe = offending_exe
        self.last_offending_hwnd = offending_hwnd
        if self.on_present_shield is not None:
            self.on_present_shield(blocked_target, offending_exe, offending_hwnd)

    def _dismiss_shield_internal(self) -> None:
        was_vis = self.shield_visible
        self.shield_visible = False
        if was_vis and self.on_dismiss_shield is not None:
            self.on_dismiss_shield()

    def _enforce_block_on_observation(
        self,
        obs: NativeWindowsObservation,
        matched_target: str,
        notify_server: bool = True,
    ) -> str:
        is_browser = is_windows_browser_exe(obs.exe_name)
        redirected = False
        if is_browser and obs.exe_name:
            redirected = redirect_distracting_browser_tab(
                exe_name=obs.exe_name,
                blocked_domain=matched_target,
                dashboard_url=self.dashboard_url,
                hwnd=obs.hwnd,
                adapter=self.telemetry_adapter,
            )
        elif not is_browser and obs.hwnd > 0:
            minimize_distracting_window(obs.hwnd, adapter=self.telemetry_adapter)

        self.blocked_attempts += 1
        if notify_server:
            self.record_blocked_attempt_on_server(matched_target)

        if is_browser and redirected:
            self.mark_shield_grace_cooldown(seconds=1.2)
            self._dismiss_shield_internal()
            self._notify_ui()
            return "redirected_browser_tab"

        self._present_shield_internal(
            blocked_target=matched_target,
            offending_exe=obs.exe_name,
            offending_hwnd=obs.hwnd,
        )
        self._notify_ui()
        return "presented_shield"

    def _is_snoozed(self, obs: NativeWindowsObservation, matched_target: str) -> bool:
        """Mirror the backend's `is_target_snoozed` so the local guard honours exception passes."""
        now_m = self._clock()
        active = {key for key, until in self.snoozed_until.items() if until > now_m}
        if not active:
            return False
        hosts = {h.strip().lower().removeprefix("www.") for h in (obs.domain, matched_target)}
        names = {*hosts, obs.app_name.strip().lower(), "__all__"}
        video_id = extract_youtube_video_id(obs.url)
        if video_id:
            names.add(f"yt:v:{video_id.lower()}")
        return bool(names & active) or any(
            host.endswith(f".{key}") for key in active if "." in key for host in hosts
        )

    def tick_fast_hyperfocus_guard(self) -> str | None:
        """
        Sub-second (`0.6s`) 2-Layer Windows Hyper-Focus Guard:
        - Updates `last_productive_hwnd` whenever foreground window is safe.
        - Layer 1: UIA browser tab redirect to `?focustime_blocked=1&domain=...` OR `SW_MINIMIZE` native game/chat.
        - Layer 2: Non-locking `560x390` `TopMost` floating Porcelain Shield (`Esc` / `Quay về` -> 5.0s cooldown).
        """
        if not self.focus_time_active or self.is_paused:
            if self.shield_visible:
                self._dismiss_shield_internal()
            obs = collect_native_windows_observation(enrich_browser=False, adapter=self.telemetry_adapter)
            self._track_productive_window_if_safe(obs)
            return None

        if not self._guard_lock.acquire(blocking=False):
            return None

        try:
            if self.grace_cooldown.is_active():
                return "grace_cooldown"

            obs = collect_native_windows_observation(enrich_browser=True, adapter=self.telemetry_adapter)
            if obs.bundle_id == "io.hungdata.LifeAnalytics" or obs.exe_name == "lifeanalytics.exe":
                return None

            matched = WindowsHyperFocusRules.match_blocked_target(
                obs,
                block_level=self.active_block_level,
                extra_domains=self.server_blocked_domains,
                extra_apps=self.server_blocked_apps,
                dynamic_targets=self.dynamic_blocked_targets,
                dashboard_host=self.config.dashboard_host,
                safe_return_host=self.config.safe_return_host,
            )

            if matched is not None and self._is_snoozed(obs, matched):
                self._dismiss_shield_internal()
                return "snoozed"

            if self.shield_visible:
                if matched is None:
                    self._dismiss_shield_internal()
                    self._track_productive_window_if_safe(obs)
                    return "auto_dismissed_safe"
                return "shield_already_visible"

            if matched is None:
                self._track_productive_window_if_safe(obs)
                return None

            return self._enforce_block_on_observation(obs, matched_target=matched, notify_server=True)
        finally:
            self._guard_lock.release()

    def dismiss_shield_and_return_to_work(self) -> dict[str, Any]:
        """
        Invoked when the user presses `Esc` or clicks `"Quay về"` on the `560x390` Floating Shield.
        Applies a 5.0-second grace cooldown, dismisses the shield, and restores `last_productive_hwnd`
        (or opens `safe_return_url` when the blocked window was a browser without a stored productive HWND).
        """
        self.mark_shield_grace_cooldown(seconds=5.0)
        offending_exe = self.last_offending_exe
        offending_hwnd = self.last_offending_hwnd
        self._dismiss_shield_internal()

        restored_hwnd = False
        opened_safe_url = False

        if self.last_productive_hwnd > 0 and self.last_productive_hwnd != offending_hwnd:
            restored_hwnd = restore_window_to_foreground(
                self.last_productive_hwnd,
                adapter=self.telemetry_adapter,
            )

        if not restored_hwnd:
            if is_windows_browser_exe(offending_exe):
                opened_safe_url = True
                try:
                    self.browser_opener(self.config.safe_return_url)
                except Exception:  # noqa: BLE001
                    opened_safe_url = False
            elif offending_hwnd > 0:
                minimize_distracting_window(offending_hwnd, adapter=self.telemetry_adapter)

        self._notify_ui()
        return {
            "grace_cooldown_sec": round(self.grace_cooldown.remaining_seconds(), 2),
            "restored_hwnd": self.last_productive_hwnd if restored_hwnd else 0,
            "opened_safe_url": opened_safe_url,
        }
