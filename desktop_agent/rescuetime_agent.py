"""
Zero-Config macOS / Cross-Platform RescueTime Background Collector (`desktop_agent`).

Upgraded with Clean-Room REA Parity:
1. Full 22-Browser Bundle-ID Registry (`applescript_webkit` & `applescript_chromium`)
   queried via `tell application id "<bundle_id>"` (Chrome, Safari, Brave, Edge, Arc,
   Opera, Vivaldi, Chromium, Yandex) without requiring any browser extension!
2. Extension-free AppleScript `FocusTime` Tab Redirector (`redirect_macos_browser_tab`)
   supporting both `block_level=1` (`-2` Distractions) and `block_level=2` (`-2` & `-1` Comms).
3. Instant macOS foreground app + Bundle ID via `/usr/bin/lsappinfo` and hardware HID
   idle seconds via `/usr/sbin/ioreg -c IOHIDSystem`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import requests

HID_IDLE_RE = re.compile(r'"HIDIdleTime"\s*=\s*(\d+)')
LS_DISPLAY_RE = re.compile(r'"LSDisplayName"\s*=\s*"([^"]+)"')
LS_BUNDLE_RE = re.compile(r'"CFBundleIdentifier"\s*=\s*"([^"]+)"')

WEBKIT_BROWSER_BUNDLE_IDS: frozenset[str] = frozenset(
    {
        "com.apple.Safari",
        "com.apple.SafariTechnologyPreview",
    }
)

CHROMIUM_BROWSER_BUNDLE_IDS: frozenset[str] = frozenset(
    {
        "com.google.Chrome",
        "com.google.Chrome.canary",
        "com.google.Chrome.beta",
        "com.google.Chrome.dev",
        "com.brave.Browser",
        "com.brave.Browser.beta",
        "com.brave.Browser.dev",
        "com.brave.Browser.nightly",
        "com.microsoft.edgemac",
        "com.microsoft.edgemac.Beta",
        "com.microsoft.edgemac.Canary",
        "com.microsoft.edgemac.Dev",
        "com.operasoftware.Opera",
        "com.operasoftware.OperaNext",
        "com.operasoftware.OperaDeveloper",
        "com.vivaldi.Vivaldi",
        "com.vivaldi.Vivaldi.snapshot",
        "company.thebrowser.Browser",  # Arc
        "org.chromium.Chromium",
        "ru.yandex.desktop.yandex-browser",
    }
)

ALL_SUPPORTED_BROWSER_BUNDLE_IDS: frozenset[str] = (
    WEBKIT_BROWSER_BUNDLE_IDS | CHROMIUM_BROWSER_BUNDLE_IDS
)

_DENIED_AUTOMATION_BUNDLES: set[str] = set()


@dataclass
class DesktopSnapshot:
    """Single real-time desktop telemetry observation."""

    source: str
    app_name: str
    bundle_id: str
    domain: str
    window_title: str
    url: str
    idle_seconds: float
    is_audible: bool
    timestamp: str


def parse_ioreg_idle_seconds(ioreg_output: str) -> float:
    """Extract hardware `HIDIdleTime` nanoseconds from `ioreg` stdout and convert to seconds."""
    match = HID_IDLE_RE.search(ioreg_output or "")
    if not match:
        return 0.0
    return round(int(match.group(1)) / 1_000_000_000.0, 2)


def parse_lsappinfo_name(lsappinfo_output: str) -> str:
    """Extract `LSDisplayName` from `/usr/bin/lsappinfo info` stdout."""
    match = LS_DISPLAY_RE.search(lsappinfo_output or "")
    return match.group(1).strip() if match else ""


def parse_lsappinfo_bundle_id(lsappinfo_output: str) -> str:
    """Extract `CFBundleIdentifier` from `/usr/bin/lsappinfo info` stdout."""
    match = LS_BUNDLE_RE.search(lsappinfo_output or "")
    return match.group(1).strip() if match else ""


def get_macos_idle_seconds() -> float:
    try:
        proc = subprocess.run(
            ["/usr/sbin/ioreg", "-c", "IOHIDSystem"],
            capture_output=True,
            text=True,
            timeout=0.8,
            check=False,
        )
        return parse_ioreg_idle_seconds(proc.stdout)
    except (OSError, subprocess.SubprocessError):
        return 0.0


def get_macos_front_app_and_bundle() -> tuple[str, str]:
    try:
        front = subprocess.run(
            ["/usr/bin/lsappinfo", "front"],
            capture_output=True,
            text=True,
            timeout=0.6,
            check=False,
        )
        asn = (front.stdout or "").strip()
        if not asn or "ASN:" not in asn:
            return "", ""
        info = subprocess.run(
            ["/usr/bin/lsappinfo", "info", "-only", "bundleid", "-only", "name", asn],
            capture_output=True,
            text=True,
            timeout=0.6,
            check=False,
        )
        return parse_lsappinfo_name(info.stdout), parse_lsappinfo_bundle_id(info.stdout)
    except (OSError, subprocess.SubprocessError):
        return "", ""


def try_enrich_macos_browser_tab(bundle_id: str) -> tuple[str, str, str]:
    """
    Non-blocking (`0.45s` cap) AppleScript lookup across all 22 WebKit & Chromium browsers
    using `tell application id "<bundle_id>"`. Caches permission denials permanently per run.
    """
    if not bundle_id or bundle_id in _DENIED_AUTOMATION_BUNDLES:
        return "", "", ""

    if bundle_id in WEBKIT_BROWSER_BUNDLE_IDS:
        script = (
            f'tell application id "{bundle_id}" to if (count of windows) > 0 then '
            'return (URL of current tab of front window) & "|||" & (name of current tab of front window)'
        )
    elif bundle_id in CHROMIUM_BROWSER_BUNDLE_IDS:
        script = (
            f'tell application id "{bundle_id}" to if (count of windows) > 0 then '
            'return (URL of active tab of front window) & "|||" & (title of active tab of front window)'
        )
    else:
        return "", "", ""

    try:
        proc = subprocess.run(
            ["/usr/bin/osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=0.45,
            check=False,
        )
        if proc.returncode != 0:
            _DENIED_AUTOMATION_BUNDLES.add(bundle_id)
            return "", "", ""
        raw = (proc.stdout or "").strip()
        if "|||" not in raw:
            return "", "", ""
        url_str, title_str = raw.split("|||", 1)
        domain = (urlparse(url_str.strip()).hostname or "").lower().lstrip("www.")
        return domain, title_str.strip(), url_str.strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        _DENIED_AUTOMATION_BUNDLES.add(bundle_id)
        return "", "", ""


def _escape_applescript_str(value: str) -> str:
    """Escape backslashes and double quotes for safe AppleScript string interpolation."""
    return (value or "").replace("\\", "\\\\").replace('"', '\\"')


def redirect_macos_browser_tab(
    bundle_id: str,
    blocked_domain: str,
    dashboard_url: str = "",
) -> bool:
    """Redirect an active distracting browser tab to the FocusTime Shield without an extension."""
    if bundle_id not in ALL_SUPPORTED_BROWSER_BUNDLE_IDS:
        return False
    resolved_dash = (
        dashboard_url or os.getenv("STREAMLIT_DASHBOARD_URL", "https://deep-work-time.streamlit.app")
    ).strip().rstrip("/")
    shield_url = f"{resolved_dash}/?focustime_blocked=1&domain={quote(blocked_domain)}"
    esc_bundle = _escape_applescript_str(bundle_id)
    esc_url = _escape_applescript_str(shield_url)
    if bundle_id in WEBKIT_BROWSER_BUNDLE_IDS:
        script = (
            f'tell application id "{esc_bundle}"\n'
            "  if (count of windows) > 0 then\n"
            "    set curU to URL of current tab of front window\n"
            f'    if curU does not contain "focustime_blocked=1" then set URL of current tab of front window to "{esc_url}"\n'
            "  end if\n"
            "end tell"
        )
    else:
        script = (
            f'tell application id "{esc_bundle}"\n'
            "  if (count of windows) > 0 then\n"
            "    set curU to URL of active tab of front window\n"
            f'    if curU does not contain "focustime_blocked=1" then set URL of active tab of front window to "{esc_url}"\n'
            "  end if\n"
            "end tell"
        )
    try:
        proc = subprocess.run(
            ["/usr/bin/osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=0.6,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def collect_desktop_snapshot(enrich_browser: bool = True) -> DesktopSnapshot:
    """Capture current foreground OS app, bundle ID, and hardware idle time."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if sys.platform == "darwin":
        app_name, bundle_id = get_macos_front_app_and_bundle()
        app_name = app_name or "macOS Desktop"
        idle_sec = get_macos_idle_seconds()
        domain, title, url = ("", "", "")
        if enrich_browser and bundle_id in ALL_SUPPORTED_BROWSER_BUNDLE_IDS:
            domain, title, url = try_enrich_macos_browser_tab(bundle_id)
        return DesktopSnapshot(
            source="desktop_agent",
            app_name=app_name,
            bundle_id=bundle_id,
            domain=domain,
            window_title=title or app_name,
            url=url,
            idle_seconds=idle_sec,
            is_audible=False,
            timestamp=now_iso,
        )

    return DesktopSnapshot(
        source="desktop_agent",
        app_name=f"{sys.platform}-session",
        bundle_id="",
        domain="",
        window_title=f"{sys.platform}-session",
        url="",
        idle_seconds=0.0,
        is_audible=False,
        timestamp=now_iso,
    )


def run_agent_loop(
    backend_url: str = "http://127.0.0.1:8000",
    user_id: str = "local_user",
    interval_sec: float = 2.0,
    once: bool = False,
    api_key: str = "",
) -> dict[str, object]:
    """Poll desktop activity and stream heartbeats to FastAPI with FocusTime enforcement."""
    endpoint = f"{backend_url.rstrip('/')}/api/v1/live/heartbeat"
    queue: deque[dict[str, object]] = deque(maxlen=250)
    http = requests.Session()
    clean_key = api_key.strip()
    if clean_key:
        if clean_key.startswith("la_dev_") or clean_key.startswith("la_sess_"):
            http.headers["Authorization"] = f"Bearer {clean_key}"
        else:
            http.headers["X-API-Key"] = clean_key

    while True:
        snap = collect_desktop_snapshot(enrich_browser=not once)
        payload: dict[str, object] = {"user_id": user_id, **asdict(snap)}
        queue.append(payload)

        last_resp: dict[str, object] = {"snapshot": payload, "backend_delivered": False}
        while queue:
            item = queue[0]
            try:
                resp = http.post(endpoint, json=item, timeout=1.8)
                if resp.ok:
                    queue.popleft()
                    api_data = resp.json()
                    last_resp = {"snapshot": payload, "backend_delivered": True, "api": api_data}
                    ft = api_data.get("focustime") or {}
                    if ft.get("is_active") and ft.get("should_block") and snap.bundle_id:
                        redirect_macos_browser_tab(
                            snap.bundle_id,
                            snap.domain or snap.app_name,
                        )
                else:
                    break
            except requests.RequestException:
                break

        if once:
            print(json.dumps(last_resp, ensure_ascii=False))
            return last_resp

        time.sleep(max(0.5, interval_sec))


def main() -> None:
    parser = argparse.ArgumentParser(description="LifeAnalytics RescueTime Background Collector")
    parser.add_argument(
        "--backend",
        default=os.getenv("BACKEND_URL", "http://127.0.0.1:8000"),
        help="FastAPI Backend URL (or env BACKEND_URL)",
    )
    parser.add_argument(
        "--api-key",
        default=os.getenv("LIFE_DEVICE_TOKEN", "") or os.getenv("LIFE_API_KEY", ""),
        help="Personal Device Token (la_dev_...) or X-API-Key (env LIFE_DEVICE_TOKEN / LIFE_API_KEY)",
    )
    parser.add_argument("--user", default="local_user", help="User identifier")
    parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Capture a single snapshot and exit")
    args = parser.parse_args()
    run_agent_loop(
        backend_url=args.backend,
        user_id=args.user,
        interval_sec=args.interval,
        once=args.once,
        api_key=args.api_key,
    )


if __name__ == "__main__":
    main()
