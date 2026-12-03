"""Unit tests for the macOS / Cross-Platform RescueTime Desktop Collector & 22-Browser Registry."""

from __future__ import annotations

from desktop_agent.rescuetime_agent import (
    ALL_SUPPORTED_BROWSER_BUNDLE_IDS,
    collect_desktop_snapshot,
    parse_ioreg_idle_seconds,
    parse_lsappinfo_bundle_id,
    parse_lsappinfo_name,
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
