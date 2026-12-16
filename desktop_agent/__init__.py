"""Zero-Config Cross-Platform macOS & Windows 10/11 RescueTime Desktop Collector Package."""

from __future__ import annotations

from desktop_agent.rescuetime_agent import (
    ALL_SUPPORTED_BROWSER_BUNDLE_IDS,
    CHROMIUM_BROWSER_BUNDLE_IDS,
    WEBKIT_BROWSER_BUNDLE_IDS,
    DesktopSnapshot,
    collect_desktop_snapshot,
    redirect_macos_browser_tab,
    run_agent_loop,
)
from desktop_agent.win32_telemetry import (
    ALL_WINDOWS_BROWSER_EXES,
    WINDOWS_CHROMIUM_BROWSERS,
    WINDOWS_GECKO_AND_OTHER_BROWSERS,
    WindowsWindowObservation,
    classify_windows_exe_category,
    clear_uia_address_cache,
    collect_windows_observation,
    compute_idle_seconds_from_ticks,
    infer_windows_browser_context_from_title,
    minimize_windows_window,
    normalize_omnibox_url,
    redirect_windows_browser_tab,
)

__all__ = [
    "ALL_SUPPORTED_BROWSER_BUNDLE_IDS",
    "ALL_WINDOWS_BROWSER_EXES",
    "CHROMIUM_BROWSER_BUNDLE_IDS",
    "DesktopSnapshot",
    "WEBKIT_BROWSER_BUNDLE_IDS",
    "WINDOWS_CHROMIUM_BROWSERS",
    "WINDOWS_GECKO_AND_OTHER_BROWSERS",
    "WindowsWindowObservation",
    "classify_windows_exe_category",
    "clear_uia_address_cache",
    "collect_desktop_snapshot",
    "collect_windows_observation",
    "compute_idle_seconds_from_ticks",
    "infer_windows_browser_context_from_title",
    "minimize_windows_window",
    "normalize_omnibox_url",
    "redirect_macos_browser_tab",
    "redirect_windows_browser_tab",
    "run_agent_loop",
]
