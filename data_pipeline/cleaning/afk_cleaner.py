"""
Smart Browser Idle & Tab-Visibility Data Cleaner for LifeAnalytics (Pure Web).

Handles:
1. UTC & `Asia/Ho_Chi_Minh` timezone normalization
2. Deterministic deduplication via `idempotency_key` / `event_uid`
3. Invalid / negative / >24h duration filtering
4. Smart Browser Tab-Hidden (`visibilitychange`) & Idle subtraction while preserving
   Passive Reading / Lecture Watching (`is_passive_reading=True` or whitelist keywords
   up to `max_passive_sec`, default 25 minutes = 1500s).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

PASSIVE_WEB_KEYWORDS = (
    "coursera",
    "edx",
    "udemy",
    "lecture",
    "bài giảng",
    "giáo trình",
    "arxiv",
    "pdf",
    "documentation",
    "docs",
)


def _to_utc(ts_val: str | datetime) -> datetime:
    if isinstance(ts_val, datetime):
        return ts_val.astimezone(timezone.utc) if ts_val.tzinfo else ts_val.replace(tzinfo=timezone.utc)
    raw = str(ts_val).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def subtract_idle_intervals(
    ev_start: datetime,
    ev_end: datetime,
    idle_intervals: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Subtract browser-hidden / idle intervals `[idle_s, idle_e]` from `[ev_start, ev_end]`."""
    if ev_end <= ev_start:
        return []
    segments: list[tuple[datetime, datetime]] = [(ev_start, ev_end)]
    for idle_s, idle_e in idle_intervals:
        if idle_e <= ev_start or idle_s >= ev_end:
            continue
        updated: list[tuple[datetime, datetime]] = []
        for seg_s, seg_e in segments:
            if idle_e <= seg_s or idle_s >= seg_e:
                updated.append((seg_s, seg_e))
            else:
                if idle_s > seg_s:
                    updated.append((seg_s, idle_s))
                if idle_e < seg_e:
                    updated.append((idle_e, seg_e))
        segments = updated
        if not segments:
            break
    return segments


def clean_web_events(
    events: list[dict[str, Any]],
    idle_windows: list[dict[str, Any]] | None = None,
    max_passive_sec: float = 1500.0,
    tz_name: str = "Asia/Ho_Chi_Minh",
) -> list[dict[str, Any]]:
    """
    Clean, deduplicate, and subtract browser tab-hidden / idle durations from Web events.
    Preserves valid Passive Learning sessions (e.g., reading docs or watching a web lecture)
    when `is_passive_reading` is True or title matches academic lecture keywords within `max_passive_sec`.
    """
    local_tz = ZoneInfo(tz_name)
    parsed_idle: list[tuple[datetime, datetime]] = []
    for iw in idle_windows or []:
        try:
            i_s = _to_utc(iw["start_ts"])
            i_e = _to_utc(iw["end_ts"])
            if i_e > i_s:
                parsed_idle.append((i_s, i_e))
        except (KeyError, ValueError, TypeError):
            continue
    parsed_idle.sort(key=lambda pair: pair[0])

    seen_keys: set[str] = set()
    cleaned: list[dict[str, Any]] = []

    for ev in events:
        try:
            start_utc = _to_utc(ev["start_ts"])
            end_utc = _to_utc(ev["end_ts"])
        except (KeyError, ValueError, TypeError):
            continue

        wall_sec = (end_utc - start_utc).total_seconds()
        raw_dur = float(ev.get("duration_sec", wall_sec))
        if wall_sec <= 0 or raw_dur <= 0 or wall_sec > 86400:
            continue

        dedup_key = str(
            ev.get("idempotency_key")
            or ev.get("event_uid")
            or f"{ev.get('source', 'web')}|{start_utc.isoformat()}|{end_utc.isoformat()}|{ev.get('title', '')}"
        )
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        title = str(ev.get("title") or "").strip()
        url = str(ev.get("url") or "").strip()
        combined_lower = f"{title} {url}".lower()
        is_passive = bool(ev.get("is_passive_reading", False)) or any(
            kw in combined_lower for kw in PASSIVE_WEB_KEYWORDS
        )

        hidden_sec = max(0.0, float(ev.get("hidden_duration_sec") or 0.0))

        # Apply interval idle subtraction if explicit idle windows were recorded
        if parsed_idle and not (is_passive and wall_sec <= max_passive_sec):
            kept_segments = subtract_idle_intervals(start_utc, end_utc, parsed_idle)
            effective_sec = sum((s_e - s_s).total_seconds() for s_s, s_e in kept_segments)
        elif hidden_sec > 0:
            if is_passive and hidden_sec <= max_passive_sec:
                effective_sec = wall_sec
            else:
                effective_sec = max(0.0, wall_sec - hidden_sec)
        else:
            effective_sec = min(raw_dur, wall_sec)

        if effective_sec <= 0:
            continue

        local_dt = start_utc.astimezone(local_tz)
        cleaned.append(
            {
                **ev,
                "idempotency_key": dedup_key,
                "start_ts": start_utc.isoformat(),
                "end_ts": end_utc.isoformat(),
                "local_date": local_dt.date().isoformat(),
                "local_hour": local_dt.hour,
                "duration_sec": round(effective_sec, 2),
                "raw_wall_sec": round(wall_sec, 2),
                "is_passive_preserved": bool(is_passive and effective_sec == wall_sec and (hidden_sec > 0 or bool(parsed_idle))),
            }
        )

    cleaned.sort(key=lambda item: item["start_ts"])
    return cleaned
