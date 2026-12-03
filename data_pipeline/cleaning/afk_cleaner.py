"""Smart AFK Subtraction & Data Cleaning Engine for LifeAnalytics.

Implements:
1. UTC & local (`Asia/Ho_Chi_Minh`) timezone normalization.
2. Invalid / zero / negative duration event filtering.
3. Exact UID & ActivityWatch heartbeat-extension deduplication.
4. Watermark-based late-arriving event reconciliation for offline devices.
5. Smart AFK interval subtraction distinguishing True AFK (away from desk)
   from Passive Learning whitelist (lectures, courses, PDF documentation)
   up to a configurable `max_passive_window_sec`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from data_pipeline.collector.activitywatch_client import (
    compute_event_uid,
    format_iso_utc,
    parse_iso_utc,
)

DEFAULT_LOCAL_TZ = "Asia/Ho_Chi_Minh"

DEFAULT_PASSIVE_DOMAINS: tuple[str, ...] = (
    "coursera.org",
    "edx.org",
    "udemy.com",
    "khanacademy.org",
    "ocw.mit.edu",
    "arxiv.org",
    "scholar.google",
    "docs.python.org",
    "kafka.apache.org",
    "spark.apache.org",
    "postgresql.org",
    "developer.android.com",
    "flutter.dev",
    "scikit-learn.org",
)

DEFAULT_PASSIVE_APPS: tuple[str, ...] = (
    "preview",
    "adobe acrobat",
    "acrobat reader",
    "skim",
    "okular",
    "evince",
    "zotero",
    "anki",
)

DEFAULT_PASSIVE_KEYWORDS: tuple[str, ...] = (
    "lecture",
    "tutorial",
    "course",
    "bài giảng",
    "bai giang",
    "khóa học",
    "khoa hoc",
    "giáo trình",
    "giao trinh",
    ".pdf",
    "documentation",
    "research paper",
    "arxiv",
    "seminar",
    "workshop",
)

DISTRACTION_EXCLUSION_KEYWORDS: tuple[str, ...] = (
    "shorts",
    "tiktok",
    "reels",
    "facebook.com",
    "instagram.com",
    "netflix",
    "gaming",
)


@dataclass
class LateEventReconciliationResult:
    """Categorized result from watermark-based late-arriving event reconciliation."""

    watermark_utc: str
    allowed_lateness_hours: float
    on_time_events: list[dict[str, Any]] = field(default_factory=list)
    late_accepted_events: list[dict[str, Any]] = field(default_factory=list)
    quarantined_events: list[dict[str, Any]] = field(default_factory=list)
    reprocess_local_dates: list[str] = field(default_factory=list)


@dataclass
class CleaningReport:
    """Summary metrics and cleaned output produced by `SmartAFKCleaner`."""

    raw_input_count: int
    dropped_invalid_count: int
    deduplicated_count: int
    afk_interval_count: int
    cleaned_events: list[dict[str, Any]]
    total_active_duration_sec: float
    total_subtracted_afk_sec: float
    total_passive_preserved_sec: float


def merge_time_ranges(ranges: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    """Merge overlapping or contiguous `(start_dt, end_dt)` pairs in O(M log M)."""
    valid = [(s, e) for s, e in ranges if e > s]
    if not valid:
        return []
    valid.sort(key=lambda pair: (pair[0], pair[1]))
    merged: list[tuple[datetime, datetime]] = [valid[0]]
    for cur_s, cur_e in valid[1:]:
        prev_s, prev_e = merged[-1]
        if cur_s <= prev_e:
            merged[-1] = (prev_s, max(prev_e, cur_e))
        else:
            merged.append((cur_s, cur_e))
    return merged


def subtract_ranges(
    base_start: datetime,
    base_end: datetime,
    cuts: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Compute interval set difference `[base_start, base_end] \\ union(cuts)`."""
    if base_end <= base_start:
        return []
    merged_cuts = merge_time_ranges(cuts)
    if not merged_cuts:
        return [(base_start, base_end)]

    remaining: list[tuple[datetime, datetime]] = []
    cursor = base_start
    for cut_s, cut_e in merged_cuts:
        if cut_e <= cursor:
            continue
        if cut_s >= base_end:
            break
        if cut_s > cursor:
            remaining.append((cursor, min(cut_s, base_end)))
        cursor = max(cursor, cut_e)
        if cursor >= base_end:
            break

    if cursor < base_end:
        remaining.append((cursor, base_end))
    return remaining


class SmartAFKCleaner:
    """Data cleaning and Smart AFK subtraction engine for personal telemetry."""

    def __init__(
        self,
        local_tz_name: str = DEFAULT_LOCAL_TZ,
        max_passive_window_sec: float = 1800.0,
        max_single_event_sec: float = 86400.0,
        min_fragment_sec: float = 0.001,
        passive_domains: tuple[str, ...] = DEFAULT_PASSIVE_DOMAINS,
        passive_apps: tuple[str, ...] = DEFAULT_PASSIVE_APPS,
        passive_keywords: tuple[str, ...] = DEFAULT_PASSIVE_KEYWORDS,
    ) -> None:
        self.local_tz = ZoneInfo(local_tz_name)
        self.local_tz_name = local_tz_name
        self.max_passive_window_sec = max(0.0, float(max_passive_window_sec))
        self.max_single_event_sec = float(max_single_event_sec)
        self.min_fragment_sec = float(min_fragment_sec)
        self.passive_domains = tuple(d.lower() for d in passive_domains)
        self.passive_apps = tuple(a.lower() for a in passive_apps)
        self.passive_keywords = tuple(k.lower() for k in passive_keywords)

    def normalize_event_timestamps(self, event: dict[str, Any]) -> dict[str, Any] | None:
        """Validate event interval and normalize timestamps to UTC + local timezone.

        Returns `None` if timestamps are missing, invalid, zero/negative duration,
        or exceed `max_single_event_sec`.
        """
        raw_start = event.get("start_ts")
        raw_end = event.get("end_ts")
        raw_dur = event.get("duration_sec")

        if raw_start is None:
            return None

        try:
            start_utc = parse_iso_utc(raw_start)
            if raw_end is not None:
                end_utc = parse_iso_utc(raw_end)
            elif raw_dur is not None:
                end_utc = start_utc + timedelta(seconds=float(raw_dur))
            else:
                return None
        except (ValueError, TypeError, OverflowError):
            return None

        computed_dur = (end_utc - start_utc).total_seconds()
        if raw_dur is not None:
            try:
                explicit_dur = float(raw_dur)
            except (ValueError, TypeError):
                return None
            if explicit_dur <= 0:
                return None

        if computed_dur <= 0 or computed_dur > self.max_single_event_sec:
            return None

        local_start = start_utc.astimezone(self.local_tz)
        local_end = end_utc.astimezone(self.local_tz)

        source = str(event.get("source") or "unknown").strip()
        device = str(event.get("device") or "desktop-local").strip()
        app = str(event.get("app") or "").strip()
        title = str(event.get("title") or "").strip()
        raw_url = event.get("url")
        url = str(raw_url).strip() if raw_url else None
        is_afk = bool(event.get("is_afk", False))
        if source == "aw-watcher-afk" and title.lower() == "afk":
            is_afk = True

        start_iso = format_iso_utc(start_utc)
        end_iso = format_iso_utc(end_utc)
        duration_sec = round(computed_dur, 3)

        event_uid = str(event.get("event_uid") or "").strip() or compute_event_uid(
            source=source,
            device=device,
            start_ts=start_iso,
            app=app,
            title=title,
            url=url,
            is_afk=is_afk,
        )

        normalized = dict(event)
        normalized.update(
            {
                "event_uid": event_uid,
                "source": source,
                "device": device,
                "start_ts": start_iso,
                "end_ts": end_iso,
                "duration_sec": duration_sec,
                "app": app,
                "title": title,
                "url": url,
                "is_afk": is_afk,
                "local_start_ts": local_start.isoformat(timespec="milliseconds"),
                "local_end_ts": local_end.isoformat(timespec="milliseconds"),
                "local_date": local_start.strftime("%Y-%m-%d"),
                "timezone": self.local_tz_name,
            }
        )
        return normalized

    @staticmethod
    def deduplicate_events(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        """Deduplicate exact UID duplicates and ActivityWatch heartbeat extensions.

        When ActivityWatch sends periodic heartbeats for an ongoing window session,
        multiple snapshots can share `(device, source, start_ts, app, title, url, is_afk)`
        with monotonically increasing `end_ts`. We keep the longest/latest snapshot.
        """
        by_heartbeat_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        seen_uids: set[str] = set()
        removed_count = 0

        for ev in events:
            uid = ev["event_uid"]
            hb_key = (
                ev["device"],
                ev["source"],
                ev["start_ts"],
                ev["app"],
                ev["title"],
                ev.get("url") or "",
                bool(ev["is_afk"]),
            )
            existing = by_heartbeat_key.get(hb_key)
            if existing is not None:
                removed_count += 1
                if parse_iso_utc(ev["end_ts"]) > parse_iso_utc(existing["end_ts"]):
                    by_heartbeat_key[hb_key] = ev
                continue

            if uid in seen_uids:
                removed_count += 1
                continue

            seen_uids.add(uid)
            by_heartbeat_key[hb_key] = ev

        deduped = sorted(
            by_heartbeat_key.values(),
            key=lambda item: (item["start_ts"], item["end_ts"], item["event_uid"]),
        )
        return deduped, removed_count

    def is_passive_learning_whitelisted(self, event: dict[str, Any]) -> bool:
        """Determine whether an activity qualifies for Passive Learning preservation.

        Examples: watching a Coursera/Udemy/YouTube academic lecture or reading
        a PDF paper/technical documentation without touching mouse or keyboard.
        """
        app_low = str(event.get("app") or "").lower()
        title_low = str(event.get("title") or "").lower()
        url_low = str(event.get("url") or "").lower()
        combined = f"{app_low} {title_low} {url_low}"

        if any(excl in combined for excl in DISTRACTION_EXCLUSION_KEYWORDS):
            return False

        if any(dom in url_low for dom in self.passive_domains):
            return True

        if any(app_token in app_low for app_token in self.passive_apps):
            return True

        if any(kw in combined for kw in self.passive_keywords):
            return True

        return False

    def reconcile_late_events(
        self,
        events: list[dict[str, Any]],
        watermark_utc: str | datetime,
        allowed_lateness_hours: float = 72.0,
    ) -> LateEventReconciliationResult:
        """Reconcile incoming events against a pipeline high-water mark.

        Events arriving after `watermark_utc` (in event-time) are `on_time`.
        Events older than `watermark_utc` but within `allowed_lateness_hours` are
        accepted as `late_accepted_events` and flag their `local_date` partitions
        for idempotent Silver/Gold recomputation. Events older than the lateness
        horizon are routed to `quarantined_events` for cold Bronze auditing.
        """
        wm_dt = parse_iso_utc(watermark_utc)
        cutoff_dt = wm_dt - timedelta(hours=max(0.0, float(allowed_lateness_hours)))

        result = LateEventReconciliationResult(
            watermark_utc=format_iso_utc(wm_dt),
            allowed_lateness_hours=float(allowed_lateness_hours),
        )
        touched_dates: set[str] = set()

        for raw_ev in events:
            norm = self.normalize_event_timestamps(raw_ev)
            if norm is None:
                continue
            end_dt = parse_iso_utc(norm["end_ts"])
            if end_dt >= wm_dt:
                result.on_time_events.append(norm)
            elif end_dt >= cutoff_dt:
                norm["is_late_arrival"] = True
                result.late_accepted_events.append(norm)
                touched_dates.add(norm["local_date"])
            else:
                norm["is_late_arrival"] = True
                result.quarantined_events.append(norm)

        result.reprocess_local_dates = sorted(touched_dates)
        return result

    def clean_events(
        self,
        raw_events: list[dict[str, Any]],
        explicit_afk_events: list[dict[str, Any]] | None = None,
    ) -> CleaningReport:
        """Execute full cleaning pipeline: normalize -> filter -> dedup -> Smart AFK subtract."""
        normalized_all: list[dict[str, Any]] = []
        dropped_invalid = 0

        combined_inputs = list(raw_events)
        if explicit_afk_events:
            combined_inputs.extend(explicit_afk_events)

        for item in combined_inputs:
            norm = self.normalize_event_timestamps(item)
            if norm is None:
                dropped_invalid += 1
            else:
                normalized_all.append(norm)

        deduped_all, deduplicated_count = self.deduplicate_events(normalized_all)

        afk_by_device: dict[str, list[tuple[datetime, datetime]]] = {}
        foreground_events: list[dict[str, Any]] = []
        raw_afk_count = 0

        for ev in deduped_all:
            if ev["source"] == "aw-watcher-afk":
                if ev["is_afk"]:
                    raw_afk_count += 1
                    afk_by_device.setdefault(ev["device"], []).append(
                        (parse_iso_utc(ev["start_ts"]), parse_iso_utc(ev["end_ts"]))
                    )
                continue

            if ev["is_afk"]:
                raw_afk_count += 1
                afk_by_device.setdefault(ev["device"], []).append(
                    (parse_iso_utc(ev["start_ts"]), parse_iso_utc(ev["end_ts"]))
                )
                continue

            foreground_events.append(ev)

        merged_afk_by_device: dict[str, list[tuple[datetime, datetime]]] = {
            dev: merge_time_ranges(ranges) for dev, ranges in afk_by_device.items()
        }

        cleaned_output: list[dict[str, Any]] = []
        total_subtracted_afk_sec = 0.0
        total_passive_preserved_sec = 0.0

        for fg in foreground_events:
            fg_start = parse_iso_utc(fg["start_ts"])
            fg_end = parse_iso_utc(fg["end_ts"])
            orig_dur = (fg_end - fg_start).total_seconds()
            dev_afk = merged_afk_by_device.get(fg["device"], [])

            is_passive_candidate = self.is_passive_learning_whitelisted(fg)
            effective_cuts: list[tuple[datetime, datetime]] = []
            event_passive_preserved = 0.0

            for afk_s, afk_e in dev_afk:
                ov_s = max(fg_start, afk_s)
                ov_e = min(fg_end, afk_e)
                if ov_e <= ov_s:
                    continue

                overlap_sec = (ov_e - ov_s).total_seconds()
                if is_passive_candidate and self.max_passive_window_sec > 0:
                    preserved_sec = min(overlap_sec, self.max_passive_window_sec)
                    event_passive_preserved += preserved_sec
                    if overlap_sec > self.max_passive_window_sec:
                        cut_start = ov_s + timedelta(seconds=self.max_passive_window_sec)
                        effective_cuts.append((cut_start, ov_e))
                else:
                    effective_cuts.append((ov_s, ov_e))

            surviving_slices = subtract_ranges(fg_start, fg_end, effective_cuts)
            surviving_dur = sum((s_e - s_s).total_seconds() for s_s, s_e in surviving_slices)
            subtracted_sec = max(0.0, orig_dur - surviving_dur)
            total_subtracted_afk_sec += subtracted_sec
            total_passive_preserved_sec += event_passive_preserved

            for seg_s, seg_e in surviving_slices:
                seg_dur = (seg_e - seg_s).total_seconds()
                if seg_dur < self.min_fragment_sec:
                    continue

                local_s = seg_s.astimezone(self.local_tz)
                local_e = seg_e.astimezone(self.local_tz)
                seg_start_iso = format_iso_utc(seg_s)
                seg_end_iso = format_iso_utc(seg_e)

                seg_event = dict(fg)
                seg_event.update(
                    {
                        "event_uid": compute_event_uid(
                            source=fg["source"],
                            device=fg["device"],
                            start_ts=seg_start_iso,
                            app=fg["app"],
                            title=fg["title"],
                            url=fg.get("url"),
                            is_afk=False,
                        ),
                        "start_ts": seg_start_iso,
                        "end_ts": seg_end_iso,
                        "duration_sec": round(seg_dur, 3),
                        "local_start_ts": local_s.isoformat(timespec="milliseconds"),
                        "local_end_ts": local_e.isoformat(timespec="milliseconds"),
                        "local_date": local_s.strftime("%Y-%m-%d"),
                        "is_passive_learning": bool(
                            is_passive_candidate and event_passive_preserved > 0
                        ),
                        "passive_preserved_sec": round(event_passive_preserved, 3),
                    }
                )
                cleaned_output.append(seg_event)

        cleaned_output.sort(key=lambda item: (item["start_ts"], item["end_ts"], item["event_uid"]))
        total_active = round(sum(ev["duration_sec"] for ev in cleaned_output), 3)

        return CleaningReport(
            raw_input_count=len(combined_inputs),
            dropped_invalid_count=dropped_invalid,
            deduplicated_count=deduplicated_count,
            afk_interval_count=raw_afk_count,
            cleaned_events=cleaned_output,
            total_active_duration_sec=total_active,
            total_subtracted_afk_sec=round(total_subtracted_afk_sec, 3),
            total_passive_preserved_sec=round(total_passive_preserved_sec, 3),
        )
