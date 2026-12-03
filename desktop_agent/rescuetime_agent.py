"""
Zero-Config macOS / Cross-Platform RescueTime Background Collector (`desktop_agent`).

macOS Highlights (Zero Accessibility Permission Prompt Required!):
1. Hardware keyboard/mouse idle seconds via `/usr/sbin/ioreg -c IOHIDSystem` (`HIDIdleTime / 1e9`).
2. Exact active foreground application via `/usr/bin/lsappinfo front` -> `/usr/bin/lsappinfo info -only name`.
3. Non-blocking (`timeout=0.45s`) optional browser tab URL & title enrichment for Chrome/Brave/Arc/Safari
   that caches permission denials so it NEVER blocks or nags the user.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

HID_IDLE_RE = re.compile(r'"HIDIdleTime"\s*=\s*(\d+)')
LS_DISPLAY_RE = re.compile(r'"LSDisplayName"\s*=\s*"([^"]+)"')

CHROMIUM_APPS = {"Google Chrome", "Brave Browser", "Arc"}
_DENIED_AUTOMATION_APPS: set[str] = set()


@dataclass
class DesktopSnapshot:
    """Single real-time desktop telemetry observation."""

    source: str
    app_name: str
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
    """Extract `LSDisplayName` from `/usr/bin/lsappinfo info -only name <asn>` stdout."""
    match = LS_DISPLAY_RE.search(lsappinfo_output or "")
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


def get_macos_front_app() -> str:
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
            return ""
        info = subprocess.run(
            ["/usr/bin/lsappinfo", "info", "-only", "name", asn],
            capture_output=True,
            text=True,
            timeout=0.6,
            check=False,
        )
        return parse_lsappinfo_name(info.stdout)
    except (OSError, subprocess.SubprocessError):
        return ""


def try_enrich_macos_browser_tab(app_name: str) -> tuple[str, str, str]:
    """
    Non-blocking (`0.45s` cap) optional AppleScript lookup for active browser URL & title.
    If Automation is not granted or times out once, remembers `app_name` and skips future calls.
    """
    if app_name in _DENIED_AUTOMATION_APPS:
        return "", "", ""

    if app_name in CHROMIUM_APPS:
        script = (
            f'tell application "{app_name}" to if (count of windows) > 0 then '
            'return (URL of active tab of front window) & "|||" & (title of active tab of front window)'
        )
    elif app_name == "Safari":
        script = (
            'tell application "Safari" to if (count of windows) > 0 then '
            'return (URL of current tab of front window) & "|||" & (name of current tab of front window)'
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
            _DENIED_AUTOMATION_APPS.add(app_name)
            return "", "", ""
        raw = (proc.stdout or "").strip()
        if "|||" not in raw:
            return "", "", ""
        url_str, title_str = raw.split("|||", 1)
        domain = (urlparse(url_str.strip()).hostname or "").lower().lstrip("www.")
        return domain, title_str.strip(), url_str.strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        _DENIED_AUTOMATION_APPS.add(app_name)
        return "", "", ""


def collect_desktop_snapshot(enrich_browser: bool = True) -> DesktopSnapshot:
    """Capture current foreground OS app and hardware idle time."""
    now_iso = datetime.now(timezone.utc).isoformat()
    if sys.platform == "darwin":
        app_name = get_macos_front_app() or "macOS Desktop"
        idle_sec = get_macos_idle_seconds()
        domain, title, url = ("", "", "")
        if enrich_browser and app_name in (CHROMIUM_APPS | {"Safari"}):
            domain, title, url = try_enrich_macos_browser_tab(app_name)
        return DesktopSnapshot(
            source="desktop_agent",
            app_name=app_name,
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
) -> dict[str, object]:
    """Poll desktop activity and stream heartbeats to FastAPI with an offline ring buffer."""
    endpoint = f"{backend_url.rstrip('/')}/api/v1/live/heartbeat"
    queue: deque[dict[str, object]] = deque(maxlen=250)
    http = requests.Session()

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
                    last_resp = {"snapshot": payload, "backend_delivered": True, "api": resp.json()}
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
    parser.add_argument("--backend", default="http://127.0.0.1:8000", help="FastAPI Backend URL")
    parser.add_argument("--user", default="local_user", help="User identifier")
    parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds")
    parser.add_argument("--once", action="store_true", help="Capture a single snapshot and exit")
    args = parser.parse_args()
    run_agent_loop(
        backend_url=args.backend,
        user_id=args.user,
        interval_sec=args.interval,
        once=args.once,
    )


if __name__ == "__main__":
    main()
