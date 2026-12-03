"""Unit tests for the macOS / Cross-Platform RescueTime Desktop Collector."""

from __future__ import annotations

from desktop_agent.rescuetime_agent import (
    collect_desktop_snapshot,
    parse_ioreg_idle_seconds,
    parse_lsappinfo_name,
)


def test_parse_ioreg_hid_idle_nanoseconds() -> None:
    sample_ioreg = '    | | |   "HIDIdleTime" = 2500000000\n'
    assert parse_ioreg_idle_seconds(sample_ioreg) == 2.5
    assert parse_ioreg_idle_seconds("no match here") == 0.0


def test_parse_lsappinfo_display_name() -> None:
    sample_ls = '"LSDisplayName"="Visual Studio Code"\n'
    assert parse_lsappinfo_name(sample_ls) == "Visual Studio Code"
    assert parse_lsappinfo_name("") == ""


def test_collect_desktop_snapshot_returns_valid_real_structure() -> None:
    snap = collect_desktop_snapshot(enrich_browser=False)
    assert snap.source == "desktop_agent"
    assert isinstance(snap.app_name, str) and len(snap.app_name) > 0
    assert snap.idle_seconds >= 0.0
