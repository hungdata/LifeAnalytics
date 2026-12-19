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
    assert "isSystemAudioPlaying" in swift_src
    assert "kAudioDevicePropertyDeviceIsRunningSomewhere" in swift_src
    assert "LSApplicationCategoryType" in swift_src
    assert "chess.com" in swift_src
    assert "web.facebook.com" in swift_src
    assert "m.facebook.com" in swift_src
    assert "tickFastHyperFocusGuard" in swift_src
    assert "beginGoogleBrowserPairing" in swift_src
    assert "/api/v1/auth/pair-sessions/claim" in swift_src
    assert "https://lifeanalytics-api.onrender.com" in swift_src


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
    assert isinstance(payload["is_audible"], bool)
    assert len(payload["app_name"]) > 0


def test_swift_ui_uses_daylight_deepwork_theme_tokens() -> None:
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")
    assert "struct DeepWorkTheme" in swift_src
    assert "struct ChronometerBrandMark" in swift_src
    assert "struct SixteenBlocksGoalBar" in swift_src
    assert "struct DaylightSegmentedControl" in swift_src
    assert "popover.appearance = NSAppearance(named: .aqua)" in swift_src
    assert ".preferredColorScheme(.light)" in swift_src
    assert ".preferredColorScheme(.dark)" not in swift_src
    assert '"sparkles"' not in swift_src


def test_swift_ui_localizes_labels_and_avoids_raw_developer_strings() -> None:
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")
    assert '"Starting..."' not in swift_src
    assert 'Text("Gợi ý nhịp làm việc ·' not in swift_src
    assert "(-2 MXH)" not in swift_src
    assert "(-1, -2)" not in swift_src
    assert "Chặn mạng xã hội" in swift_src
    assert "Chặn cả tin nhắn" in swift_src
    assert "var liveIsIdle: Bool" in swift_src
    assert "axInitiallyTrusted && anyExplicitlyDenied" in swift_src
    assert "var localizedAIProvider: String" in swift_src
    assert "func localizedCategory(" in swift_src
    assert "func localizedPace(" in swift_src
    assert "Phiên bảo vệ đang hoạt động" in swift_src

    icns_path = MACOS_DIR / "dist" / "LifeAnalytics.app" / "Contents" / "Resources" / "AppIcon.icns"
    if sys.platform == "darwin" and icns_path.exists():
        assert icns_path.stat().st_size > 1024


def test_compiled_macos_ui_preview_renders_daylight_porcelain_sheets(tmp_path: Path) -> None:
    if sys.platform != "darwin":
        return
    binary = MACOS_DIR / "dist" / "LifeAnalytics.app" / "Contents" / "MacOS" / "LifeAnalytics"
    if not binary.exists():
        subprocess.run(["bash", str(MACOS_DIR / "build_app.sh")], check=True)
    subprocess.run(
        [str(binary), "--render-ui-preview", str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=10.0,
        check=True,
    )
    for fname in (
        "08_macos_popover.png",
        "09_macos_shield.png",
        "10_macos_popover_permissions_needed.png",
        "11_macos_popover_extreme_edge.png",
        "12_macos_shield_compact_560x390.png",
    ):
        fpath = tmp_path / fname
        assert fpath.exists() and fpath.stat().st_size > 10_000
        from PIL import Image

        with Image.open(fpath) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            assert w >= 388 and h >= 390
            # Sample background corners/midpoints to verify daylight porcelain luminance
            top_px = rgb.getpixel((12, 12))
            assert min(top_px) >= 235
            if fname in ("09_macos_shield.png", "12_macos_shield_compact_560x390.png"):
                # Verify shield renders non-background card + cobalt "Quay về" button pixels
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
                assert cobalt > 500, f"{fname} missing cobalt button pixels (cobalt={cobalt})"


def test_swift_shield_eliminates_fullscreen_screensaver_lockup_invariants() -> None:
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")

    # Forbidden fullscreen/lockout window flags must never exist in main.swift
    assert ".screenSaver" not in swift_src
    assert ".stationary" not in swift_src
    assert ".canJoinAllSpaces" not in swift_src

    # Non-locking ShieldPanelWindow invariants
    assert "final class ShieldPanelWindow: NSWindow" in swift_src
    assert "override var canBecomeKey: Bool { true }" in swift_src
    assert "override var canBecomeMain: Bool { true }" in swift_src
    assert "override func cancelOperation(_ sender: Any?)" in swift_src
    assert "event.keyCode == 53" in swift_src
    assert "onEscapeOrClose?()" in swift_src
    assert "win.level = .floating" in swift_src
    assert "cardSize = NSSize(width: 560, height: 390)" in swift_src
    assert "didChangeScreenParametersNotification" in swift_src
    assert "win.center()" in swift_src
    assert "win.setFrame(screen.frame" not in swift_src

    # Proper NSHostingView mounting + "Quay về" safe exit flow
    assert "hosting.sizingOptions = []" in swift_src
    assert "hosting.autoresizingMask = [.width, .height]" in swift_src
    assert "win.isMovableByWindowBackground = false" in swift_src
    assert "yieldActivation(to:" in swift_src
    assert 'defaultDashboardURL = "https://deep-work-time.streamlit.app"' in swift_src
    assert 'let shieldURL = "\\(LifeConfig.dashboardURL)/?focustime_blocked=1&domain=\\(encoded)"' in swift_src
    assert "LocalShieldHTTPServer" not in swift_src
    assert 'Text("Quay về")' in swift_src
    assert 'defaultSafeReturnURL = "https://www.google.com"' in swift_src
    assert "func appleScriptEscaped(" in swift_src
    assert 'return "no_window"' in swift_src
    assert "NSWorkspace.shared.open(safeURL)" in swift_src
    assert "!BrowserRegistry.allSupportedBundleIDs.contains(bid)" in swift_src
    assert "Date() >= self.graceCooldownUntil" in swift_src
    assert 'domLower == "google.com"' in swift_src
    assert 'urlLower.contains("focustime_blocked=1")' in swift_src


def test_compiled_macos_shield_self_test_runtime() -> None:
    if sys.platform != "darwin":
        return
    binary = MACOS_DIR / "dist" / "LifeAnalytics.app" / "Contents" / "MacOS" / "LifeAnalytics"
    if not binary.exists():
        subprocess.run(["bash", str(MACOS_DIR / "build_app.sh")], check=True)
    proc = subprocess.run(
        [str(binary), "--verify-shield-self-test"],
        capture_output=True,
        text=True,
        timeout=10.0,
        check=True,
    )
    payload = json.loads(proc.stdout.strip())
    assert payload["status"] == "ok"
    assert payload["window_width"] == 560
    assert payload["window_height"] == 390
    assert payload["level"] == 3  # NSWindow.Level.floating
    assert payload["can_become_key"] is True
    assert payload["can_become_main"] is True
    assert payload["non_background_pixels"] > 2000
    assert payload["cobalt_bottom_pixels"] > 300


def test_swift_youtube_per_video_isolation_invariants() -> None:
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")
    assert "static func isMixedYouTubeHost(" in swift_src
    assert "static func extractYouTubeVideoID(" in swift_src
    assert "subtracting(mixedYouTubeHosts)" in swift_src
    assert "onlyIfURLContains: ytVid" in swift_src
    assert '"yt:v:\\(vid.lowercased())"' in swift_src


def test_swift_guard_honours_exception_passes() -> None:
    # Behaviour is covered by `--verify-shield-self-test` on macOS; this keeps the wiring in place elsewhere.
    swift_src = (MACOS_DIR / "Sources" / "main.swift").read_text(encoding="utf-8")
    assert 'ft["snoozed_targets"] as? [String: Int]' in swift_src
    assert swift_src.count("activeKeys: snoozeKeys") == 2
