"""
RescueTime Productivity Pulse (0–100) & Mathematical Focus Score (35/30/20/15) Engine.

1. `calculate_productivity_pulse(events)`:
   Maps RescueTime's 5-level scale (`+2`->1.0, `+1`->0.75, `0`->0.50, `-1`->0.25, `-2`->0.0)
   weighted by active duration into `pulse_score` in `[0, 100]`, plus exact 5-level breakdown.
2. `calculate_focus_score(...)`:
   4-pillar behavioral Focus Score (35% Goal Ratio, 30% Session Continuity,
   20% Context-Switch Discipline, 15% Daily Goal Completion).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from ml_engine.openai_service import LEVEL_WEIGHTS, classify_rescuetime_activity


@dataclass
class FocusScoreResult:
    """Structured result of the 4-pillar Focus Score calculation."""

    total_score: float
    band_label: str
    study_subscore: float
    continuity_subscore: float
    discipline_subscore: float
    goal_subscore: float
    normalized_weights: tuple[float, float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def calculate_productivity_pulse(events: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Compute RescueTime `Productivity Pulse (0–100)` and 5-level time breakdown.
    Updates smoothly from the very first second of activity (zero 5-minute lag).
    """
    buckets: dict[int, float] = {2: 0.0, 1: 0.0, 0: 0.0, -1: 0.0, -2: 0.0}

    for ev in events:
        dur = max(0.0, float(ev.get("duration_sec", 0.0)))
        if dur <= 0.0:
            continue
        if "productivity_level" in ev and ev["productivity_level"] is not None:
            lvl = max(-2, min(2, int(ev["productivity_level"])))
        else:
            inferred = classify_rescuetime_activity(
                app_name=str(ev.get("app_name", "")),
                domain=str(ev.get("domain", "")),
                title=str(ev.get("title", "")),
            )
            lvl = int(inferred["productivity_level"])
        buckets[lvl] += dur

    total_sec = sum(buckets.values())
    if total_sec <= 0.0:
        pulse = 0.0
    else:
        weighted_sum = sum(sec * LEVEL_WEIGHTS[lvl] for lvl, sec in buckets.items())
        pulse = round((weighted_sum / total_sec) * 100.0, 1)

    focus_work_sec = buckets[2] + buckets[1]
    distracting_sec = buckets[-1] + buckets[-2]

    if total_sec <= 0.0:
        pulse_band = "Chưa ghi nhận"
    elif pulse >= 75.0:
        pulse_band = "Very Productive"
    elif pulse >= 60.0:
        pulse_band = "Productive"
    elif pulse >= 45.0:
        pulse_band = "Neutral"
    else:
        pulse_band = "Distracted"

    return {
        "pulse_score": float(np.clip(pulse, 0.0, 100.0)),
        "pulse_band": pulse_band,
        "total_active_sec": round(total_sec, 1),
        "focus_work_sec": round(focus_work_sec, 1),
        "neutral_sec": round(buckets[0], 1),
        "distracting_sec": round(distracting_sec, 1),
        "level_plus_2_sec": round(buckets[2], 1),
        "level_plus_1_sec": round(buckets[1], 1),
        "level_0_sec": round(buckets[0], 1),
        "level_minus_1_sec": round(buckets[-1], 1),
        "level_minus_2_sec": round(buckets[-2], 1),
    }


def calculate_focus_score(
    study_hours: float,
    study_goal_hours: float = 4.0,
    avg_session_min: float = 45.0,
    social_media_hours: float = 0.0,
    tab_switches: int = 0,
    completed_goals: int = 1,
    total_goals: int = 1,
    weights: tuple[float, float, float, float] = (0.35, 0.30, 0.20, 0.15),
    target_session_min: float = 50.0,
) -> FocusScoreResult:
    """Compute bounded Focus Score in `[0, 100]` from RescueTime / Web session metrics."""
    w_arr = np.maximum(np.asarray(weights, dtype=float), 0.0)
    w_sum = float(w_arr.sum())
    if w_sum <= 0.0:
        norm_w = (0.35, 0.30, 0.20, 0.15)
    else:
        norm_w = tuple(float(x / w_sum) for x in w_arr)  # type: ignore[assignment]

    safe_goal = max(float(study_goal_hours), 0.25)
    study_subscore = float(np.clip((max(0.0, float(study_hours)) / safe_goal) * 100.0, 0.0, 100.0))

    safe_target_sess = max(float(target_session_min), 15.0)
    continuity_subscore = float(
        np.clip((max(0.0, float(avg_session_min)) / safe_target_sess) * 100.0, 0.0, 100.0)
    )

    switch_penalty = 0.045 * max(0, int(tab_switches))
    social_ratio = max(0.0, float(social_media_hours)) / max(
        float(study_hours) + float(social_media_hours), 1.0
    )
    discipline_subscore = float(100.0 * np.exp(-(switch_penalty + 1.25 * social_ratio)))

    if int(total_goals) <= 0:
        goal_subscore = study_subscore
    else:
        goal_subscore = float(
            np.clip((max(0, int(completed_goals)) / int(total_goals)) * 100.0, 0.0, 100.0)
        )

    raw_total = (
        norm_w[0] * study_subscore
        + norm_w[1] * continuity_subscore
        + norm_w[2] * discipline_subscore
        + norm_w[3] * goal_subscore
    )
    total_score = round(float(np.clip(raw_total, 0.0, 100.0)), 1)

    if total_score >= 85.0:
        band = "Xuất sắc"
    elif total_score >= 70.0:
        band = "Khá tốt"
    elif total_score >= 50.0:
        band = "Trung bình"
    else:
        band = "Cần cải thiện"

    return FocusScoreResult(
        total_score=total_score,
        band_label=band,
        study_subscore=round(study_subscore, 1),
        continuity_subscore=round(continuity_subscore, 1),
        discipline_subscore=round(discipline_subscore, 1),
        goal_subscore=round(goal_subscore, 1),
        normalized_weights=norm_w,
    )
