"""
Pure-Web Behavioral Statistics Aggregator (Pure NumPy matrix operations).

Computes:
- 7x24 Study & Coding Heatmap matrix (`Mon..Sun` x `00h..23h`)
- Peak Focus Window (`HH:00 - HH+1:00`)
- Browser Tab-Switch Distraction Rate per Study Hour
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

PRODUCTIVE_CATEGORIES = {"Coding", "Education", "Productivity"}


def _to_local_dt(ts_raw: str, tz_name: str) -> datetime:
    cleaned = ts_raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(tz_name))


def build_7x24_study_heatmap(
    events: list[dict[str, Any]],
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> np.ndarray:
    """Return a `(7, 24)` float matrix of active productive minutes by weekday and hour."""
    matrix = np.zeros((7, 24), dtype=float)
    for ev in events:
        if ev.get("category", "Education") not in PRODUCTIVE_CATEGORIES:
            continue
        dur_min = max(0.0, float(ev.get("duration_sec", 0.0))) / 60.0
        if dur_min <= 0 or not ev.get("start_ts"):
            continue
        try:
            local_dt = _to_local_dt(str(ev["start_ts"]), tz_name)
        except ValueError:
            continue
        matrix[local_dt.weekday(), local_dt.hour] += dur_min
    return np.round(matrix, 2)


def compute_peak_focus_window(
    events: list[dict[str, Any]],
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> str:
    """Identify the top productive 1-hour slot in the user's local timezone."""
    heatmap = build_7x24_study_heatmap(events, tz_name=tz_name)
    hourly_totals = heatmap.sum(axis=0)
    if float(hourly_totals.max()) <= 0.0:
        return "Chưa đủ dữ liệu"
    best_hour = int(np.argmax(hourly_totals))
    return f"{best_hour:02d}:00 – {(best_hour + 1) % 24:02d}:00"


def summarize_web_behavior(
    events: list[dict[str, Any]],
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> dict[str, Any]:
    """Compute core pure-web behavioral metrics across recorded sessions."""
    prod_sec = sum(
        float(e.get("duration_sec", 0.0))
        for e in events
        if e.get("category") in PRODUCTIVE_CATEGORIES
    )
    social_sec = sum(
        float(e.get("duration_sec", 0.0))
        for e in events
        if e.get("category") == "Social Media"
    )
    total_switches = sum(int(e.get("tab_switches", 0)) for e in events)
    study_hours = prod_sec / 3600.0
    switches_per_hour = total_switches / max(study_hours, 0.25) if prod_sec > 0 else 0.0

    return {
        "study_hours": round(study_hours, 2),
        "social_media_hours": round(social_sec / 3600.0, 2),
        "tab_switches": total_switches,
        "tab_switches_per_study_hour": round(switches_per_hour, 2),
        "peak_window": compute_peak_focus_window(events, tz_name=tz_name),
        "session_count": len(events),
    }
