"""
Stage 5 Behavioral Analytics, Time-Window Splitting, Chronotype Goal Pace,
Context-Switch Transition Extraction & Multi-Day Trend Aggregation.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"
DEFAULT_PACE_START_HOUR = 7
DEFAULT_PACE_SPAN_HOURS = 14.0


def _parse_dt(ts_raw: Any, tz: ZoneInfo) -> datetime | None:
    if isinstance(ts_raw, datetime):
        dt = ts_raw if ts_raw.tzinfo else ts_raw.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz)
    raw = str(ts_raw or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def _event_level(ev: dict[str, Any]) -> int:
    if ev.get("productivity_level") is not None:
        try:
            return max(-2, min(2, int(ev["productivity_level"])))
        except (TypeError, ValueError):
            pass
    cat = str(ev.get("category") or "")
    if cat in {"Coding", "Education"}:
        return 2
    if cat == "Productivity":
        return 1
    if cat in {"Social Media", "Entertainment"}:
        return -2
    if cat == "Personal":
        return -1
    return 0


def _event_label(ev: dict[str, Any]) -> str:
    return str(ev.get("domain") or ev.get("app_name") or ev.get("title") or "Unknown").strip() or "Unknown"


def split_interval_by_hour(
    start_ts: Any,
    end_ts: Any,
    duration_sec: float,
    tz: ZoneInfo,
    target_date: date | None = None,
) -> dict[date, dict[int, float]]:
    """
    Split an activity event accurately across local hour and midnight boundaries.

    If `end_ts` is missing or invalid relative to `start_ts`, falls back to
    `start_ts + duration_sec`. Returns `{local_date: {hour_0_23: seconds}}`.
    """
    dur = max(0.0, float(duration_sec or 0.0))
    if dur <= 0.0:
        return {}

    start_dt = _parse_dt(start_ts, tz)
    if start_dt is None:
        return {}

    end_dt = _parse_dt(end_ts, tz)
    if end_dt is None or end_dt <= start_dt:
        end_dt = start_dt + timedelta(seconds=dur)

    wall_span = (end_dt - start_dt).total_seconds()
    if wall_span <= 0.0:
        return {}

    # Scale active duration uniformly across wall-clock span when AFK/gap trimming occurred.
    active_scale = min(1.0, dur / wall_span)
    allocated: dict[date, dict[int, float]] = {}

    cursor = start_dt
    while cursor < end_dt:
        next_hour = (cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        chunk_end = min(end_dt, next_hour)
        chunk_sec = (chunk_end - cursor).total_seconds() * active_scale
        cur_date = cursor.date()
        if (target_date is None or cur_date == target_date) and chunk_sec > 0.0:
            day_map = allocated.setdefault(cur_date, {})
            day_map[cursor.hour] = day_map.get(cursor.hour, 0.0) + chunk_sec
        cursor = chunk_end

    return allocated


def aggregate_hourly_buckets_for_date(
    events: list[dict[str, Any]],
    target_date: date,
    tz_name: str = DEFAULT_TIMEZONE,
) -> list[dict[str, Any]]:
    """Aggregate focus, neutral, and distracting minutes per hour for `target_date`."""
    tz = ZoneInfo(tz_name)
    hourly_map: dict[int, dict[str, float]] = {
        h: {"focus_min": 0.0, "neutral_min": 0.0, "distracting_min": 0.0} for h in range(24)
    }

    for ev in events:
        dur = max(0.0, float(ev.get("duration_sec") or 0.0))
        if dur <= 0.0:
            continue
        lvl = _event_level(ev)
        split = split_interval_by_hour(
            ev.get("start_time") or ev.get("start_ts"),
            ev.get("end_time") or ev.get("end_ts"),
            dur,
            tz=tz,
            target_date=target_date,
        )
        day_hours = split.get(target_date, {})
        for hr, sec in day_hours.items():
            mins = sec / 60.0
            if lvl > 0:
                hourly_map[hr]["focus_min"] += mins
            elif lvl < 0:
                hourly_map[hr]["distracting_min"] += mins
            else:
                hourly_map[hr]["neutral_min"] += mins

    return [
        {
            "hour": h,
            "focus_min": round(vals["focus_min"], 2),
            "neutral_min": round(vals["neutral_min"], 2),
            "distracting_min": round(vals["distracting_min"], 2),
        }
        for h, vals in sorted(hourly_map.items())
    ]


def compute_real_avg_session_min(events: list[dict[str, Any]], min_slice_sec: float = 0.0) -> dict[str, Any]:
    """
    Compute true average and longest duration (minutes) across productive events
    (`productivity_level > 0`), never artificially flooring short fragmented sessions.
    """
    prod_durations_sec = [
        float(ev.get("duration_sec") or 0.0)
        for ev in events
        if _event_level(ev) > 0 and float(ev.get("duration_sec") or 0.0) > min_slice_sec
    ]
    if not prod_durations_sec:
        return {
            "avg_session_min": 0.0,
            "longest_session_min": 0.0,
            "productive_session_count": 0,
        }
    return {
        "avg_session_min": round((sum(prod_durations_sec) / len(prod_durations_sec)) / 60.0, 2),
        "longest_session_min": round(max(prod_durations_sec) / 60.0, 2),
        "productive_session_count": len(prod_durations_sec),
    }


def _default_day_fraction(now_local: datetime) -> float:
    return max(
        0.05,
        min(1.0, (now_local.hour + now_local.minute / 60.0 - DEFAULT_PACE_START_HOUR) / DEFAULT_PACE_SPAN_HOURS),
    )


def build_chronotype_profile(
    historical_events: list[dict[str, Any]],
    exclude_date: date | None = None,
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """
    Build a user's 24-hour productive activity distribution from historical days
    to classify their chronotype (`Sáng`, `Chiều`, `Tối / Đêm`, or `Cân bằng`).
    """
    tz = ZoneInfo(tz_name)
    hourly_sec = [0.0] * 24
    active_dates: set[date] = set()

    for ev in historical_events:
        if _event_level(ev) <= 0:
            continue
        dur = max(0.0, float(ev.get("duration_sec") or 0.0))
        if dur <= 0.0:
            continue
        split = split_interval_by_hour(
            ev.get("start_time") or ev.get("start_ts"),
            ev.get("end_time") or ev.get("end_ts"),
            dur,
            tz=tz,
        )
        for d, hmap in split.items():
            if exclude_date is not None and d >= exclude_date:
                continue
            day_total = sum(hmap.values())
            if day_total > 0.0:
                active_dates.add(d)
            for hr, sec in hmap.items():
                hourly_sec[hr] += sec

    total_sec = sum(hourly_sec)
    if total_sec <= 0.0:
        return {
            "active_days": 0,
            "total_productive_min": 0.0,
            "hourly_shares": [0.0] * 24,
            "cumulative_shares": [0.0] * 24,
            "peak_hour": None,
            "chronotype_label": "Chưa đủ lịch sử",
        }

    shares = [round(sec / total_sec, 4) for sec in hourly_sec]
    cdf: list[float] = []
    running = 0.0
    for sec in hourly_sec:
        running += sec / total_sec
        cdf.append(round(min(1.0, running), 4))

    morning_share = sum(hourly_sec[5:12]) / total_sec
    afternoon_share = sum(hourly_sec[12:18]) / total_sec
    evening_night_share = (sum(hourly_sec[18:24]) + sum(hourly_sec[0:5])) / total_sec
    peak_hour = max(range(24), key=lambda h: hourly_sec[h])

    if evening_night_share >= 0.45:
        chrono_label = "Tối / Đêm"
    elif morning_share >= 0.45:
        chrono_label = "Buổi sáng"
    elif afternoon_share >= 0.45:
        chrono_label = "Buổi chiều"
    else:
        chrono_label = "Cân bằng cả ngày"

    return {
        "active_days": len(active_dates),
        "total_productive_min": round(total_sec / 60.0, 1),
        "hourly_shares": shares,
        "cumulative_shares": cdf,
        "peak_hour": peak_hour,
        "chronotype_label": chrono_label,
    }


def compute_adaptive_goal_pace(
    now_local: datetime,
    focus_work_hours: float,
    goal_hours: float,
    historical_events: list[dict[str, Any]] | None = None,
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """
    Compute personalized Goal Pace using historical chronotype CDF blended smoothly
    with the default schedule when history is sparse.

    `goal_pace_message` always stays within `{"Goal met!", "On pace", "Tight pace"}`.
    """
    safe_goal = max(0.25, float(goal_hours or 4.0))
    default_frac = _default_day_fraction(now_local)
    profile = build_chronotype_profile(
        historical_events or [],
        exclude_date=now_local.date(),
        tz_name=tz_name,
    )

    active_days = int(profile["active_days"])
    hist_min = float(profile["total_productive_min"])
    if active_days >= 1 and hist_min >= 30.0:
        cur_hr = now_local.hour
        prev_cdf = profile["cumulative_shares"][cur_hr - 1] if cur_hr > 0 else 0.0
        cur_cdf = profile["cumulative_shares"][cur_hr]
        emp_frac = prev_cdf + (cur_cdf - prev_cdf) * (now_local.minute / 60.0)
        emp_frac = max(0.05, min(1.0, emp_frac))

        # Bayesian shrinkage toward default until 5+ active historical days exist.
        weight = min(1.0, active_days / 5.0)
        expected_fraction = max(0.05, min(1.0, weight * emp_frac + (1.0 - weight) * default_frac))
        mode = "chronotype" if active_days >= 3 else "blended"
    else:
        expected_fraction = default_frac
        mode = "default"

    expected_hours_by_now = round(safe_goal * expected_fraction, 2)
    if focus_work_hours >= safe_goal:
        pace_msg = "Goal met!"
    elif focus_work_hours >= expected_hours_by_now * 0.85:
        pace_msg = "On pace"
    else:
        pace_msg = "Tight pace"

    return {
        "goal_pace_message": pace_msg,
        "goal_pace_detail": {
            "mode": mode,
            "expected_fraction": round(expected_fraction, 3),
            "expected_hours_by_now": expected_hours_by_now,
            "actual_hours": round(focus_work_hours, 2),
            "active_history_days": active_days,
            "chronotype_label": profile["chronotype_label"],
            "peak_hour": profile["peak_hour"],
        },
        "chronotype_profile": profile,
    }


def extract_context_transitions(
    events: list[dict[str, Any]],
    max_gap_sec: float = 300.0,
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """
    Extract chronological context switches (`source -> target`) and timeline segments
    for Sankey Flow & Context-Switch Timeline visualizations.
    """
    tz = ZoneInfo(tz_name)
    ordered: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for ev in events:
        dur = max(0.0, float(ev.get("duration_sec") or 0.0))
        if dur <= 0.0:
            continue
        s_dt = _parse_dt(ev.get("start_time") or ev.get("start_ts"), tz)
        if s_dt is None:
            continue
        e_dt = _parse_dt(ev.get("end_time") or ev.get("end_ts"), tz)
        if e_dt is None or e_dt <= s_dt:
            e_dt = s_dt + timedelta(seconds=dur)
        ordered.append((s_dt, e_dt, ev))

    ordered.sort(key=lambda item: item[0])

    timeline_segments: list[dict[str, Any]] = []
    edge_map: dict[tuple[str, str, str], dict[str, Any]] = {}

    for idx, (s_dt, e_dt, ev) in enumerate(ordered):
        lbl = _event_label(ev)
        lvl = _event_level(ev)
        dur = round(float(ev.get("duration_sec") or (e_dt - s_dt).total_seconds()), 1)
        timeline_segments.append(
            {
                "label": lbl,
                "app_name": str(ev.get("app_name") or "Web"),
                "category": str(ev.get("category") or "Other"),
                "productivity_level": lvl,
                "start_iso": s_dt.isoformat(),
                "end_iso": e_dt.isoformat(),
                "duration_sec": dur,
            }
        )
        if idx == 0:
            continue

        prev_s, prev_e, prev_ev = ordered[idx - 1]
        prev_lbl = _event_label(prev_ev)
        prev_lvl = _event_level(prev_ev)
        gap_sec = (s_dt - prev_e).total_seconds()
        if prev_lbl == lbl or gap_sec > max_gap_sec:
            continue

        if prev_lvl > 0 and lvl < 0:
            t_type = "distraction_leak"
        elif prev_lvl < 0 and lvl > 0:
            t_type = "recovery"
        elif prev_lvl > 0 and lvl > 0:
            t_type = "productive_shift"
        else:
            t_type = "other"

        key = (prev_lbl, lbl, t_type)
        bucket = edge_map.get(key)
        if bucket is None:
            edge_map[key] = {
                "source": prev_lbl,
                "target": lbl,
                "transition_type": t_type,
                "source_level": prev_lvl,
                "target_level": lvl,
                "count": 1,
                "target_duration_sec": dur,
                "total_gap_sec": max(0.0, gap_sec),
            }
        else:
            bucket["count"] += 1
            bucket["target_duration_sec"] = round(bucket["target_duration_sec"] + dur, 1)
            bucket["total_gap_sec"] += max(0.0, gap_sec)

    transitions = []
    for row in edge_map.values():
        cnt = row["count"]
        transitions.append(
            {
                "source": row["source"],
                "target": row["target"],
                "transition_type": row["transition_type"],
                "count": cnt,
                "target_duration_sec": round(row["target_duration_sec"], 1),
                "avg_gap_sec": round(row["total_gap_sec"] / cnt, 1),
            }
        )

    transitions.sort(key=lambda r: (r["transition_type"] == "distraction_leak", r["count"], r["target_duration_sec"]), reverse=True)
    return {
        "transitions": transitions[:25],
        "timeline_segments": timeline_segments[-60:],
        "leak_count": sum(r["count"] for r in transitions if r["transition_type"] == "distraction_leak"),
        "recovery_count": sum(r["count"] for r in transitions if r["transition_type"] == "recovery"),
    }


def build_multiday_trend(
    events: list[dict[str, Any]],
    end_date: date | None = None,
    days: int = 14,
    goal_hours: float = 4.0,
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """Build daily productivity trends over the trailing `days` window."""
    from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse

    tz = ZoneInfo(tz_name)
    anchor_date = end_date or datetime.now(tz).date()
    span_days = max(1, min(90, int(days)))
    start_date = anchor_date - timedelta(days=span_days - 1)

    by_day: dict[date, list[dict[str, Any]]] = {
        start_date + timedelta(days=offset): [] for offset in range(span_days)
    }

    for ev in events:
        s_dt = _parse_dt(ev.get("start_time") or ev.get("start_ts"), tz)
        if s_dt is None:
            continue
        ev_date = s_dt.date()
        if ev_date in by_day:
            by_day[ev_date].append(ev)

    series: list[dict[str, Any]] = []
    for cur_d in sorted(by_day.keys()):
        day_events = by_day[cur_d]
        pulse = calculate_productivity_pulse(day_events)
        avg_info = compute_real_avg_session_min(day_events)
        focus_h = pulse["focus_work_sec"] / 3600.0
        dist_h = pulse["distracting_sec"] / 3600.0
        switches = sum(int(e.get("tab_switches", 0)) for e in day_events)
        if pulse["total_active_sec"] > 0.0:
            fscore = calculate_focus_score(
                study_hours=focus_h,
                study_goal_hours=goal_hours,
                avg_session_min=avg_info["avg_session_min"],
                social_media_hours=dist_h,
                tab_switches=switches,
                completed_goals=1 if focus_h >= goal_hours else 0,
                total_goals=1,
            ).total_score
        else:
            fscore = 0.0

        series.append(
            {
                "date": cur_d.isoformat(),
                "focus_hours": round(focus_h, 2),
                "distracting_hours": round(dist_h, 2),
                "total_active_hours": round(pulse["total_active_sec"] / 3600.0, 2),
                "productivity_pulse": pulse["pulse_score"],
                "focus_score": fscore,
                "avg_session_min": avg_info["avg_session_min"],
                "event_count": len(day_events),
                "goal_met": focus_h >= goal_hours,
            }
        )

    active_rows = [r for r in series if r["total_active_hours"] > 0.0]
    recent_7 = [r for r in series[-7:] if r["total_active_hours"] > 0.0]
    prev_7 = [r for r in series[-14:-7] if r["total_active_hours"] > 0.0]

    mean_focus_7d = round(sum(r["focus_hours"] for r in recent_7) / len(recent_7), 2) if recent_7 else 0.0
    mean_focus_prev = round(sum(r["focus_hours"] for r in prev_7) / len(prev_7), 2) if prev_7 else 0.0
    mean_score_7d = round(sum(r["focus_score"] for r in recent_7) / len(recent_7), 1) if recent_7 else 0.0

    return {
        "days": span_days,
        "daily_series": series,
        "summary": {
            "active_days": len(active_rows),
            "mean_focus_hours_7d": mean_focus_7d,
            "mean_focus_hours_prev_7d": mean_focus_prev,
            "focus_hours_delta_7d": round(mean_focus_7d - mean_focus_prev, 2),
            "mean_focus_score_7d": mean_score_7d,
            "goal_met_days": sum(1 for r in active_rows if r["goal_met"]),
        },
    }
