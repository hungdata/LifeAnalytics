"""
Mathematical Focus Score (0–100) Calculator for LifeAnalytics Pure-Web Edition.

Weights (default 35% / 30% / 20% / 15%):
- 35%: Study/Coding Goal Achievement Ratio (`S_study`)
- 30%: Deep Focus Session Continuity (`S_continuity`, benchmark 50 min uninterrupted)
- 20%: Browser Tab-Switch & Distraction Discipline (`S_discipline`)
- 15%: Daily Goal Completion Rate (`S_goals`)
Zero heavy ML dependencies — pure Python + NumPy.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np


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
    """Compute bounded Focus Score in `[0, 100]` from Web session metrics."""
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
