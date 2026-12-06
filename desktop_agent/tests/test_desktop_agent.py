"""Unit tests for the macOS / Cross-Platform RescueTime Desktop Collector & 22-Browser Registry."""

from __future__ import annotations

import subprocess

import pytest

from desktop_agent.rescuetime_agent import (
    ALL_SUPPORTED_BROWSER_BUNDLE_IDS,
    collect_desktop_snapshot,
    parse_ioreg_idle_seconds,
    parse_lsappinfo_bundle_id,
    parse_lsappinfo_name,
    redirect_macos_browser_tab,
)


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
