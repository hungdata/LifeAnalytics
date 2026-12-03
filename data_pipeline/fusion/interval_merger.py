"""Cross-Device Data Fusion & Sweep-Line Interval Merger for LifeAnalytics.

Implements:
1. O(N log N) Sweep-Line Interval Union across multi-device telemetry so wall-clock
   active time never exceeds physical reality (e.g. 60m MacBook + 20m overlapping
   Android = 60m active union, NOT 80m).
2. O(N log N) Temporal Join across Desktop (MacBook/Windows/Linux) and Mobile
   (Android UsageStats) with intra-device watcher priority resolution.
3. Explicit `is_multitasking_overlap` detection when Mobile `Social Media` /
   `Entertainment` overlaps Desktop `Education` / `Coding` / `Productivity`.
4. Sessionization (`focus_sessions` builder) with configurable micro-break gap
   threshold (`max_gap_sec`, default 300s = 5m) and interruption accounting.
"""

from __future__ import annotations

import hashlib
import heapq
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from data_pipeline.collector.activitywatch_client import format_iso_utc, parse_iso_utc

PRODUCTIVE_CATEGORIES: frozenset[str] = frozenset({"Education", "Coding", "Productivity"})
DISTRACTING_CATEGORIES: frozenset[str] = frozenset({"Social Media", "Entertainment"})

SOURCE_PRIORITY: dict[str, int] = {
    "aw-watcher-vscode": 40,
    "aw-watcher-web": 35,
    "aw-watcher-window": 20,
    "android-usagestats": 30,
    "mobile-usagestats": 30,
}


def infer_device_type(event: dict[str, Any]) -> str:
    """Infer `'mobile'` or `'desktop'` from explicit metadata, watcher source, or device ID."""
    explicit = str(event.get("device_type") or "").strip().lower()
    if explicit in {"mobile", "android", "ios", "phone"}:
        return "mobile"
    if explicit in {"desktop", "laptop", "macbook", "pc"}:
        return "desktop"

    source = str(event.get("source") or "").strip().lower()
    device = str(event.get("device") or "").strip().lower()
    combined = f"{source} {device}"

    mobile_tokens = ("android", "usagestats", "mobile", "phone", "pixel", "galaxy", "ios")
    if any(tok in combined for tok in mobile_tokens):
        return "mobile"
    return "desktop"


def infer_category_hint(event: dict[str, Any]) -> str:
    """Fallback category inference when upstream ML classifier has not labeled the event yet."""
    explicit = str(event.get("category") or "").strip()
    if explicit:
        return explicit

    source = str(event.get("source") or "").lower()
    app = str(event.get("app") or "").lower()
    title = str(event.get("title") or "").lower()
    url = str(event.get("url") or "").lower()
    text = f"{app} {title} {url}"

    if source == "aw-watcher-vscode" or any(
        tok in text
        for tok in ("vs code", "vscode", "pycharm", "intellij", "terminal", "iterm", "github.com")
    ):
        return "Coding"

    if any(
        tok in text
        for tok in (
            "tiktok",
            "facebook",
            "instagram",
            "threads",
            "twitter",
            "x.com",
            "zalo",
            "messenger",
            "reddit",
        )
    ):
        return "Social Media"

    if any(
        tok in text
        for tok in (
            "coursera",
            "udemy",
            "edx",
            "lecture",
            "bài giảng",
            "khóa học",
            "arxiv",
            ".pdf",
            "documentation",
            "anki",
        )
    ):
        return "Education"

    if any(tok in text for tok in ("netflix", "spotify", "steam", "valorant", "shorts", "reels")):
        return "Entertainment"

    if any(tok in text for tok in ("notion", "obsidian", "calendar", "slack", "docs.google")):
        return "Productivity"

    return "Other"


def sweep_line_merge_intervals(
    intervals: list[tuple[datetime, datetime]],
) -> tuple[list[tuple[datetime, datetime]], float]:
    """Merge overlapping or contiguous intervals in O(N log N) time via sweep-line.

    Returns:
        `(merged_intervals, total_union_seconds)`
    """
    valid = [(s, e) for s, e in intervals if e > s]
    if not valid:
        return [], 0.0

    valid.sort(key=lambda item: (item[0], item[1]))
    merged: list[tuple[datetime, datetime]] = [valid[0]]

    for cur_s, cur_e in valid[1:]:
        last_s, last_e = merged[-1]
        if cur_s <= last_e:
            if cur_e > last_e:
                merged[-1] = (last_s, cur_e)
        else:
            merged.append((cur_s, cur_e))

    total_union_sec = round(sum((e - s).total_seconds() for s, e in merged), 3)
    return merged, total_union_sec


@dataclass
class FocusSession:
    """Continuous deep/study focus block synthesized from fused timeline segments."""

    session_id: str
    start_ts: str
    end_ts: str
    wall_duration_sec: float
    net_focus_sec: float
    pure_uninterrupted_focus_sec: float
    multitasking_overlap_sec: float
    interruption_count: int
    dominant_category: str
    devices_involved: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert session dataclass into serializable dictionary."""
        return {
            "session_id": self.session_id,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "wall_duration_sec": self.wall_duration_sec,
            "net_focus_sec": self.net_focus_sec,
            "pure_uninterrupted_focus_sec": self.pure_uninterrupted_focus_sec,
            "multitasking_overlap_sec": self.multitasking_overlap_sec,
            "interruption_count": self.interruption_count,
            "dominant_category": self.dominant_category,
            "devices_involved": list(self.devices_involved),
        }


@dataclass
class CrossDeviceFusionResult:
    """Complete result of cross-device sweep-line interval fusion and sessionization."""

    raw_event_count: int
    raw_unmerged_duration_sec: float
    wall_clock_active_sec: float
    deduplicated_overlap_sec: float
    cross_device_overlap_sec: float
    multitasking_overlap_sec: float
    merged_union_intervals: list[dict[str, Any]]
    timeline_segments: list[dict[str, Any]]
    focus_sessions: list[dict[str, Any]]


class CrossDeviceIntervalMerger:
    """Cross-device temporal join, overlap detector, and focus sessionizer."""

    def __init__(
        self,
        session_gap_threshold_sec: float = 300.0,
        min_session_duration_sec: float = 60.0,
    ) -> None:
        self.session_gap_threshold_sec = max(0.0, float(session_gap_threshold_sec))
        self.min_session_duration_sec = max(0.0, float(min_session_duration_sec))

    @staticmethod
    def _select_best_active(
        heap: list[tuple[datetime, int, int, dict[str, Any]]],
        slice_start: datetime,
    ) -> dict[str, Any] | None:
        """Evict expired intervals from heap and pick highest-priority active event."""
        while heap and heap[0][0] <= slice_start:
            heapq.heappop(heap)
        if not heap:
            return None
        # Number of concurrent watchers on a single human device is small (<= 4).
        best_entry = max(heap, key=lambda entry: (entry[1], entry[0], -entry[2]))
        return best_entry[3]

    def fuse_events(self, events: list[dict[str, Any]]) -> CrossDeviceFusionResult:
        """Fuse Desktop + Mobile cleaned intervals in O(N log N) sweep-line pass."""
        prepared: list[tuple[datetime, datetime, int, str, dict[str, Any]]] = []
        raw_spans: list[tuple[datetime, datetime]] = []
        raw_unmerged_sec = 0.0

        for idx, ev in enumerate(events):
            if ev.get("is_afk", False):
                continue
            s_dt = parse_iso_utc(ev["start_ts"])
            e_dt = parse_iso_utc(ev["end_ts"])
            if e_dt <= s_dt:
                continue

            dur = (e_dt - s_dt).total_seconds()
            raw_unmerged_sec += dur
            raw_spans.append((s_dt, e_dt))

            dev_type = infer_device_type(ev)
            cat = infer_category_hint(ev)
            prio = SOURCE_PRIORITY.get(str(ev.get("source") or "").lower(), 10)
            if ev.get("url"):
                prio += 2

            enriched = dict(ev)
            enriched["device_type"] = dev_type
            enriched["category"] = cat
            prepared.append((s_dt, e_dt, prio, dev_type, enriched))

        merged_tuples, wall_clock_active_sec = sweep_line_merge_intervals(raw_spans)
        merged_union_dicts = [
            {
                "start_ts": format_iso_utc(s),
                "end_ts": format_iso_utc(e),
                "duration_sec": round((e - s).total_seconds(), 3),
            }
            for s, e in merged_tuples
        ]

        if not prepared:
            return CrossDeviceFusionResult(
                raw_event_count=0,
                raw_unmerged_duration_sec=0.0,
                wall_clock_active_sec=0.0,
                deduplicated_overlap_sec=0.0,
                cross_device_overlap_sec=0.0,
                multitasking_overlap_sec=0.0,
                merged_union_intervals=[],
                timeline_segments=[],
                focus_sessions=[],
            )

        prepared.sort(key=lambda item: (item[0], item[1]))
        coords = sorted({s for s, _, _, _, _ in prepared} | {e for _, e, _, _, _ in prepared})

        desktop_heap: list[tuple[datetime, int, int, dict[str, Any]]] = []
        mobile_heap: list[tuple[datetime, int, int, dict[str, Any]]] = []

        ptr = 0
        n_events = len(prepared)
        atomic_segments: list[dict[str, Any]] = []
        cross_device_overlap_sec = 0.0
        multitasking_overlap_sec = 0.0

        for i in range(len(coords) - 1):
            t0 = coords[i]
            t1 = coords[i + 1]
            if t1 <= t0:
                continue

            while ptr < n_events and prepared[ptr][0] <= t0:
                s_dt, e_dt, prio, dev_type, ev_dict = prepared[ptr]
                if e_dt > t0:
                    entry = (e_dt, prio, ptr, ev_dict)
                    if dev_type == "mobile":
                        heapq.heappush(mobile_heap, entry)
                    else:
                        heapq.heappush(desktop_heap, entry)
                ptr += 1

            desk_ev = self._select_best_active(desktop_heap, t0)
            mob_ev = self._select_best_active(mobile_heap, t0)

            if desk_ev is None and mob_ev is None:
                continue

            slice_dur = (t1 - t0).total_seconds()
            is_cross_overlap = desk_ev is not None and mob_ev is not None
            is_multitasking = False

            if is_cross_overlap:
                assert desk_ev is not None and mob_ev is not None
                cross_device_overlap_sec += slice_dur
                desk_cat = desk_ev["category"]
                mob_cat = mob_ev["category"]

                if (
                    desk_cat in PRODUCTIVE_CATEGORIES and mob_cat in DISTRACTING_CATEGORIES
                ) or (
                    mob_cat in PRODUCTIVE_CATEGORIES and desk_cat in DISTRACTING_CATEGORIES
                ):
                    is_multitasking = True
                    multitasking_overlap_sec += slice_dur

                primary = desk_ev
                secondary = mob_ev
            elif desk_ev is not None:
                primary = desk_ev
                secondary = None
            else:
                assert mob_ev is not None
                primary = mob_ev
                secondary = None

            segment = {
                "start_dt": t0,
                "end_dt": t1,
                "duration_sec": slice_dur,
                "primary_device": primary["device"],
                "primary_device_type": primary["device_type"],
                "secondary_device": secondary["device"] if secondary else None,
                "category": primary["category"],
                "secondary_category": secondary["category"] if secondary else None,
                "app": primary.get("app", ""),
                "title": primary.get("title", ""),
                "secondary_app": secondary.get("app") if secondary else None,
                "is_cross_device_overlap": is_cross_overlap,
                "is_multitasking_overlap": is_multitasking,
            }

            if atomic_segments and self._can_coalesce(atomic_segments[-1], segment):
                prev = atomic_segments[-1]
                prev["end_dt"] = t1
                prev["duration_sec"] += slice_dur
            else:
                atomic_segments.append(segment)

        timeline_segments: list[dict[str, Any]] = []
        for seg in atomic_segments:
            timeline_segments.append(
                {
                    "start_ts": format_iso_utc(seg["start_dt"]),
                    "end_ts": format_iso_utc(seg["end_dt"]),
                    "duration_sec": round(seg["duration_sec"], 3),
                    "primary_device": seg["primary_device"],
                    "primary_device_type": seg["primary_device_type"],
                    "secondary_device": seg["secondary_device"],
                    "category": seg["category"],
                    "secondary_category": seg["secondary_category"],
                    "app": seg["app"],
                    "title": seg["title"],
                    "secondary_app": seg["secondary_app"],
                    "is_cross_device_overlap": seg["is_cross_device_overlap"],
                    "is_multitasking_overlap": seg["is_multitasking_overlap"],
                }
            )

        focus_sessions = [
            sess.to_dict() for sess in self.build_focus_sessions(timeline_segments)
        ]

        dedup_overlap = max(0.0, raw_unmerged_sec - wall_clock_active_sec)
        return CrossDeviceFusionResult(
            raw_event_count=len(prepared),
            raw_unmerged_duration_sec=round(raw_unmerged_sec, 3),
            wall_clock_active_sec=round(wall_clock_active_sec, 3),
            deduplicated_overlap_sec=round(dedup_overlap, 3),
            cross_device_overlap_sec=round(cross_device_overlap_sec, 3),
            multitasking_overlap_sec=round(multitasking_overlap_sec, 3),
            merged_union_intervals=merged_union_dicts,
            timeline_segments=timeline_segments,
            focus_sessions=focus_sessions,
        )

    @staticmethod
    def _can_coalesce(prev: dict[str, Any], cur: dict[str, Any]) -> bool:
        """Check if two contiguous elementary slices share identical state."""
        if prev["end_dt"] != cur["start_dt"]:
            return False
        keys = (
            "primary_device",
            "primary_device_type",
            "secondary_device",
            "category",
            "secondary_category",
            "app",
            "title",
            "secondary_app",
            "is_cross_device_overlap",
            "is_multitasking_overlap",
        )
        return all(prev[k] == cur[k] for k in keys)

    def build_focus_sessions(self, timeline_segments: list[dict[str, Any]]) -> list[FocusSession]:
        """Group productive timeline segments into cohesive `FocusSession` blocks.

        Consecutive productive blocks separated by a gap `<= session_gap_threshold_sec`
        (and without standalone distracting segments longer than the gap threshold)
        are bridged into a single focus session while tracking multitasking overlaps
        and interruption counts.
        """
        sessions: list[FocusSession] = []
        current_Group: list[dict[str, Any]] = []
        intervening_interruptions = 0

        def finalize_group(group: list[dict[str, Any]], extra_interruptions: int) -> None:
            if not group:
                return
            start_dt = parse_iso_utc(group[0]["start_ts"])
            end_dt = parse_iso_utc(group[-1]["end_ts"])
            wall_dur = (end_dt - start_dt).total_seconds()
            net_focus = sum(float(item["duration_sec"]) for item in group)
            if net_focus < self.min_session_duration_sec:
                return

            mt_overlap = sum(
                float(item["duration_sec"])
                for item in group
                if item.get("is_multitasking_overlap")
            )
            mt_episodes = sum(1 for item in group if item.get("is_multitasking_overlap"))
            cat_totals: dict[str, float] = {}
            devices: set[str] = set()
            for item in group:
                cat = str(item["category"])
                cat_totals[cat] = cat_totals.get(cat, 0.0) + float(item["duration_sec"])
                if item.get("primary_device"):
                    devices.add(str(item["primary_device"]))
                if item.get("secondary_device"):
                    devices.add(str(item["secondary_device"]))

            dominant_cat = max(cat_totals.items(), key=lambda kv: kv[1])[0]
            start_iso = format_iso_utc(start_dt)
            end_iso = format_iso_utc(end_dt)
            sid = hashlib.sha256(
                f"{start_iso}|{end_iso}|{dominant_cat}".encode("utf-8")
            ).hexdigest()[:24]

            sessions.append(
                FocusSession(
                    session_id=sid,
                    start_ts=start_iso,
                    end_ts=end_iso,
                    wall_duration_sec=round(wall_dur, 3),
                    net_focus_sec=round(net_focus, 3),
                    pure_uninterrupted_focus_sec=round(max(0.0, net_focus - mt_overlap), 3),
                    multitasking_overlap_sec=round(mt_overlap, 3),
                    interruption_count=extra_interruptions + mt_episodes,
                    dominant_category=dominant_cat,
                    devices_involved=sorted(devices),
                )
            )

        pending_distraction = 0
        for seg in timeline_segments:
            cat = str(seg.get("category") or "")
            if cat not in PRODUCTIVE_CATEGORIES:
                if current_Group and cat in DISTRACTING_CATEGORIES:
                    pending_distraction += 1
                continue

            if not current_Group:
                current_Group = [seg]
                intervening_interruptions = 0
                pending_distraction = 0
                continue

            prev_end = parse_iso_utc(current_Group[-1]["end_ts"])
            cur_start = parse_iso_utc(seg["start_ts"])
            gap_sec = (cur_start - prev_end).total_seconds()

            if gap_sec <= self.session_gap_threshold_sec:
                current_Group.append(seg)
                intervening_interruptions += pending_distraction
                pending_distraction = 0
            else:
                finalize_group(current_Group, intervening_interruptions)
                current_Group = [seg]
                intervening_interruptions = 0
                pending_distraction = 0

        if current_Group:
            finalize_group(current_Group, intervening_interruptions)

        return sessions
