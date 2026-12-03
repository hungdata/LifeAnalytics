"""
Pure-Web Cross-Source Interval Fusion Engine ($O(N \\log N)$ Sweep-Line).

Merges overlapping intervals across Web Focus Room sessions, GitHub coding commits,
Google Calendar `.ics` blocks, and `.csv` study logs so simultaneous web tabs or
overlapping GitHub commits + Focus Timer never double-count wall-clock active time.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _parse_utc(ts_str: str | datetime) -> datetime:
    if isinstance(ts_str, datetime):
        return ts_str.astimezone(timezone.utc) if ts_str.tzinfo else ts_str.replace(tzinfo=timezone.utc)
    cleaned = str(ts_str).strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def merge_web_intervals(events: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Execute an $O(N \\log N)$ sweep-line union across Web data sources.

    Guarantees Wall-Clock Conservation:
      60m Web Focus Room (`09:00-10:00`) + 20m overlapping Social/Secondary Web Tab
      or GitHub Push (`09:20-09:40`) -> 60m merged union (`3600s`), with `1200s` (20m)
      explicitly flagged as `overlap_sec` (`is_multitasking_overlap=True`), NEVER 80m!
    """
    if not events:
        return {
            "merged_intervals": [],
            "annotated_events": [],
            "total_union_sec": 0.0,
            "total_raw_sec": 0.0,
            "overlap_sec": 0.0,
        }

    indexed: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for ev in events:
        s_dt = _parse_utc(ev["start_ts"])
        e_dt = _parse_utc(ev["end_ts"])
        if e_dt > s_dt:
            indexed.append((s_dt, e_dt, dict(ev)))

    if not indexed:
        return {
            "merged_intervals": [],
            "annotated_events": [],
            "total_union_sec": 0.0,
            "total_raw_sec": 0.0,
            "overlap_sec": 0.0,
        }

    # Sort by start_ts ascending, then longest end_ts first
    indexed.sort(key=lambda item: (item[0], -item[1].timestamp()))

    merged: list[dict[str, Any]] = []
    annotated: list[dict[str, Any]] = []
    total_raw_sec = 0.0
    overlap_sec = 0.0

    cur_start, cur_end, first_ev = indexed[0]
    cur_sources = {str(first_ev.get("source", "web"))}
    cur_categories = {str(first_ev.get("category", "Education"))}
    total_raw_sec += (cur_end - cur_start).total_seconds()
    annotated.append({**first_ev, "is_multitasking_overlap": False, "overlap_duration_sec": 0.0})

    for s_dt, e_dt, ev in indexed[1:]:
        dur = (e_dt - s_dt).total_seconds()
        total_raw_sec += dur

        if s_dt < cur_end:
            shared_end = min(cur_end, e_dt)
            inter_sec = max(0.0, (shared_end - s_dt).total_seconds())
            overlap_sec += inter_sec
            cur_end = max(cur_end, e_dt)
            cur_sources.add(str(ev.get("source", "web")))
            cur_categories.add(str(ev.get("category", "Other")))
            annotated.append(
                {
                    **ev,
                    "is_multitasking_overlap": inter_sec > 0,
                    "overlap_duration_sec": round(inter_sec, 2),
                }
            )
        else:
            merged.append(
                {
                    "start_ts": cur_start.isoformat(),
                    "end_ts": cur_end.isoformat(),
                    "duration_sec": round((cur_end - cur_start).total_seconds(), 2),
                    "sources": sorted(cur_sources),
                    "categories": sorted(cur_categories),
                    "has_multitasking_overlap": len(cur_sources) > 1 or len(cur_categories) > 1,
                }
            )
            cur_start, cur_end = s_dt, e_dt
            cur_sources = {str(ev.get("source", "web"))}
            cur_categories = {str(ev.get("category", "Other"))}
            annotated.append({**ev, "is_multitasking_overlap": False, "overlap_duration_sec": 0.0})

    merged.append(
        {
            "start_ts": cur_start.isoformat(),
            "end_ts": cur_end.isoformat(),
            "duration_sec": round((cur_end - cur_start).total_seconds(), 2),
            "sources": sorted(cur_sources),
            "categories": sorted(cur_categories),
            "has_multitasking_overlap": len(cur_sources) > 1 or len(cur_categories) > 1,
        }
    )

    total_union_sec = round(sum(m["duration_sec"] for m in merged), 2)
    return {
        "merged_intervals": merged,
        "annotated_events": annotated,
        "total_union_sec": total_union_sec,
        "total_raw_sec": round(total_raw_sec, 2),
        "overlap_sec": round(overlap_sec, 2),
    }


def build_focus_sessions(
    events: list[dict[str, Any]],
    max_gap_sec: float = 300.0,
    productive_categories: tuple[str, ...] = ("Coding", "Education", "Productivity"),
) -> list[dict[str, Any]]:
    """Group contiguous Web productive intervals within `max_gap_sec` into Deep Focus Sessions."""
    prod_items: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for ev in events:
        if ev.get("category") not in productive_categories:
            continue
        s_dt = _parse_utc(ev["start_ts"])
        e_dt = _parse_utc(ev["end_ts"])
        if e_dt > s_dt:
            prod_items.append((s_dt, e_dt, ev))

    if not prod_items:
        return []

    prod_items.sort(key=lambda item: item[0])
    sessions: list[dict[str, Any]] = []

    sess_start, sess_end, first = prod_items[0]
    tab_switches = int(first.get("tab_switches") or 0)
    titles = [str(first.get("title") or "")]

    for s_dt, e_dt, ev in prod_items[1:]:
        gap = (s_dt - sess_end).total_seconds()
        if gap <= max_gap_sec:
            sess_end = max(sess_end, e_dt)
            tab_switches += int(ev.get("tab_switches") or 0)
            if ev.get("title"):
                titles.append(str(ev["title"]))
        else:
            sessions.append(
                {
                    "start_ts": sess_start.isoformat(),
                    "end_ts": sess_end.isoformat(),
                    "duration_sec": round((sess_end - sess_start).total_seconds(), 2),
                    "tab_switches": tab_switches,
                    "tasks": list(dict.fromkeys(t for t in titles if t)),
                }
            )
            sess_start, sess_end = s_dt, e_dt
            tab_switches = int(ev.get("tab_switches") or 0)
            titles = [str(ev.get("title") or "")]

    sessions.append(
        {
            "start_ts": sess_start.isoformat(),
            "end_ts": sess_end.isoformat(),
            "duration_sec": round((sess_end - sess_start).total_seconds(), 2),
            "tab_switches": tab_switches,
            "tasks": list(dict.fromkeys(t for t in titles if t)),
        }
    )
    return sessions
