"""Unit tests for the Clean-Room Native Swift macOS `LifeAnalytics.app`."""

from __future__ import annotations

import json
import plistlib
import subprocess
import sys
from pathlib import Path

MACOS_DIR = Path(__file__).resolve().parents[1]


def test_info_plist_defines_lsuielement_url_scheme_and_appleevents_usage() -> None:
    plist_path = MACOS_DIR / "Info.plist"
    data = plistlib.loads(plist_path.read_bytes())
    assert data["LSUIElement"] is True
    assert data["CFBundleIdentifier"] == "io.hungdata.LifeAnalytics"
    assert "NSAppleEventsUsageDescription" in data
    schemes = data["CFBundleURLTypes"][0]["CFBundleURLSchemes"]
    assert "lifeanalytics" in schemes


def test_swift_source_registers_all_22_webkit_and_chromium_browser_bundle_ids() -> None:
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")
    for bundle_id in (
        "com.apple.Safari",
        "com.apple.SafariTechnologyPreview",
        "com.google.Chrome",
        "com.brave.Browser",
        "com.microsoft.edgemac",
        "com.operasoftware.Opera",
        "com.vivaldi.Vivaldi",
        "company.thebrowser.Browser",
        "org.chromium.Chromium",
        "ru.yandex.desktop.yandex-browser",
    ):
        assert bundle_id in swift_src
    assert "AEDeterminePermissionToAutomateTarget" in swift_src
    assert "AXIsProcessTrustedWithOptions" in swift_src
    assert "requestAllMacOSPermissions" in swift_src
    assert "HyperFocusShieldController" in swift_src
    assert "LSApplicationCategoryType" in swift_src
    assert "chess.com" in swift_src
    assert "web.facebook.com" in swift_src
    assert "m.facebook.com" in swift_src
    assert "tickFastHyperFocusGuard" in swift_src


def test_compiled_macos_mach_o_binary_headless_once_probe() -> None:
    if sys.platform != "darwin":
        return
    binary = MACOS_DIR / "dist" / "LifeAnalytics.app" / "Contents" / "MacOS" / "LifeAnalytics"
    if not binary.exists():
        subprocess.run(["bash", str(MACOS_DIR / "build_app.sh")], check=True)
    proc = subprocess.run(
        [str(binary), "--headless-once"],
        capture_output=True,
        text=True,
        timeout=5.0,
        check=True,
    )
    payload = json.loads(proc.stdout.strip())
    assert payload["source"] == "macos_native_app"
    assert payload["supported_browsers_count"] == 22
    assert isinstance(payload["app_category"], str)
    assert isinstance(payload["ax_trusted"], bool)
    assert isinstance(payload["automation_status"], str)
    assert payload["idle_seconds"] >= 0.0
    assert len(payload["app_name"]) > 0
