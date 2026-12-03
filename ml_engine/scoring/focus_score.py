"""Mathematical Focus Score (0–100) Calculator & Personalized Weight Fitter.

Implements the 4-component behavioral Focus Score formula:
1. 35% Study/Work Goal Achievement Ratio (`S_goal`)
2. 30% Deep Focus Session Continuity (`S_continuity`)
3. 20% Context-Switching & Interruption Purity / Anti-Penalty (`S_purity`)
4. 15% Daily Goal Completion Rate (`S_completion`)

Qualitative Vietnamese performance bands:
- [80, 100]: "Xuất sắc"
- [65, 80):  "Khá tốt"
- [45, 65):  "Trung bình"
- [0, 45):   "Cần cải thiện"
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

DEFAULT_FOCUS_WEIGHTS: Tuple[float, float, float, float] = (0.35, 0.30, 0.20, 0.15)

QUALITATIVE_BANDS: Tuple[Tuple[float, str], ...] = (
    (80.0, "Xuất sắc"),
    (65.0, "Khá tốt"),
    (45.0, "Trung bình"),
    (0.0, "Cần cải thiện"),
)


def classify_focus_band(score: float) -> str:
    """Map a bounded `[0, 100]` Focus Score to its Vietnamese qualitative band."""
    clamped = max(0.0, min(100.0, float(score)))
    for threshold, label in QUALITATIVE_BANDS:
        if clamped >= threshold:
            return label
    return "Cần cải thiện"


def _clip_unit(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _project_onto_bounded_simplex(
    v: np.ndarray, min_weight: float = 0.05
) -> np.ndarray:
    """Project vector `v` onto `{w : sum(w) == 1, w_i >= min_weight}` in O(D log D)."""
    d = len(v)
    if min_weight * d >= 1.0:
        raise ValueError(f"min_weight={min_weight} * dim={d} must be < 1.0")
    residual_mass = 1.0 - min_weight * d
    shifted = np.asarray(v, dtype=np.float64) - min_weight

    # Euclidean projection of `shifted` onto `{u >= 0 : sum(u) == residual_mass}`
    u_sorted = np.sort(shifted)[::-1]
    cssv = np.cumsum(u_sorted) - residual_mass
    ind = np.arange(1, d + 1, dtype=np.float64)
    cond = u_sorted - cssv / ind > 0
    rho = int(np.nonzero(cond)[0][-1])
    theta = cssv[rho] / float(rho + 1)
    u_proj = np.maximum(shifted - theta, 0.0)
    return u_proj + min_weight


@dataclass(frozen=True)
class FocusMetricsInput:
    """Daily behavioral telemetry required to evaluate Focus Score."""

    study_minutes: float
    target_study_minutes: float = 240.0
    avg_focus_session_minutes: float = 0.0
    session_durations_min: Optional[Sequence[float]] = None
    context_switches: int = 0
    social_media_minutes: float = 0.0
    multitasking_overlap_minutes: float = 0.0
    completed_goals: Optional[int] = None
    total_goals: Optional[int] = None
    goal_completion_rate: Optional[float] = None


@dataclass(frozen=True)
class FocusScoreResult:
    """Detailed breakdown of the composite Focus Score and its 4 sub-scores."""

    focus_score: float
    qualitative_band: str
    goal_achievement_subscore: float
    deep_continuity_subscore: float
    interruption_purity_subscore: float
    daily_goal_completion_subscore: float
    weights: Tuple[float, float, float, float]
    weighted_contributions: Dict[str, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "focus_score": round(self.focus_score, 2),
            "qualitative_band": self.qualitative_band,
            "subscores": {
                "goal_achievement": round(self.goal_achievement_subscore, 2),
                "deep_continuity": round(self.deep_continuity_subscore, 2),
                "interruption_purity": round(self.interruption_purity_subscore, 2),
                "daily_goal_completion": round(self.daily_goal_completion_subscore, 2),
            },
            "weights": {
                "goal_achievement": round(self.weights[0], 4),
                "deep_continuity": round(self.weights[1], 4),
                "interruption_purity": round(self.weights[2], 4),
                "daily_goal_completion": round(self.weights[3], 4),
            },
            "weighted_contributions": {
                k: round(v, 2) for k, v in self.weighted_contributions.items()
            },
        }


class FocusScoreCalculator:
    """Bounded, monotonic calculator for the 4-pillar Focus Score `[0, 100]`."""

    def __init__(
        self,
        weights: Tuple[float, float, float, float] = DEFAULT_FOCUS_WEIGHTS,
        reference_session_minutes: float = 45.0,
        switch_rate_penalty_alpha: float = 0.06,
        social_ratio_penalty_alpha: float = 1.20,
        overlap_ratio_penalty_alpha: float = 1.50,
    ) -> None:
        if len(weights) != 4 or any(w < 0.0 for w in weights):
            raise ValueError("Focus weights must be a 4-tuple of non-negative floats.")
        total_w = sum(weights)
        if total_w <= 0.0:
            raise ValueError("Sum of Focus weights must be strictly positive.")
        self.weights: Tuple[float, float, float, float] = (
            weights[0] / total_w,
            weights[1] / total_w,
            weights[2] / total_w,
            weights[3] / total_w,
        )
        self.reference_session_minutes = max(5.0, float(reference_session_minutes))
        self.switch_rate_penalty_alpha = max(0.0, float(switch_rate_penalty_alpha))
        self.social_ratio_penalty_alpha = max(0.0, float(social_ratio_penalty_alpha))
        self.overlap_ratio_penalty_alpha = max(0.0, float(overlap_ratio_penalty_alpha))

    def compute_goal_achievement_subscore(
        self, study_minutes: float, target_study_minutes: float
    ) -> float:
        """Component 1 (35%): Bounded ratio of active study/work minutes vs. daily target."""
        clean_study = max(0.0, float(study_minutes))
        if target_study_minutes <= 0.0:
            return 100.0 if clean_study > 0.0 else 0.0
        ratio = clean_study / float(target_study_minutes)
        return 100.0 * _clip_unit(ratio)

    def compute_deep_continuity_subscore(
        self,
        avg_focus_session_minutes: float = 0.0,
        session_durations_min: Optional[Sequence[float]] = None,
    ) -> float:
        """Component 2 (30%): Smooth saturation curve rewarding sustained deep-work blocks.

        Reaches 80/100 at `reference_session_minutes` (45 min) and 96/100 at 90 min:
        `S_continuity = 100 * (1 - exp(-ln(5) * L_eff / L_ref))`
        """
        if session_durations_min is not None:
            valid = [max(0.0, float(d)) for d in session_durations_min if float(d) > 0.0]
            if valid:
                total_dur = sum(valid)
                # Length-biased continuity (\sum d_i^2 / \sum d_i) avoids punishing a brief lookup
                effective_len = sum(d * d for d in valid) / total_dur
            else:
                effective_len = 0.0
        else:
            effective_len = max(0.0, float(avg_focus_session_minutes))

        if effective_len <= 0.0:
            return 0.0

        decay_rate = math.log(5.0) / self.reference_session_minutes
        score = 100.0 * (1.0 - math.exp(-decay_rate * effective_len))
        return max(0.0, min(100.0, score))

    def compute_interruption_purity_subscore(
        self,
        study_minutes: float,
        context_switches: int = 0,
        social_media_minutes: float = 0.0,
        multitasking_overlap_minutes: float = 0.0,
    ) -> float:
        """Component 3 (20%): Exponential penalty for context switches, social spillover & overlap."""
        clean_study = max(0.0, float(study_minutes))
        clean_switches = max(0.0, float(context_switches))
        clean_social = max(0.0, float(social_media_minutes))
        clean_overlap = max(0.0, float(multitasking_overlap_minutes))

        active_hours = max(1.0, (clean_study + clean_social) / 60.0)
        switches_per_hour = clean_switches / active_hours
        social_spillover_ratio = clean_social / max(60.0, clean_study + clean_social)
        overlap_ratio = clean_overlap / max(30.0, clean_study)

        distraction_index = (
            self.switch_rate_penalty_alpha * switches_per_hour
            + self.social_ratio_penalty_alpha * social_spillover_ratio
            + self.overlap_ratio_penalty_alpha * overlap_ratio
        )
        score = 100.0 * math.exp(-distraction_index)
        return max(0.0, min(100.0, score))

    def compute_daily_goal_completion_subscore(
        self,
        completed_goals: Optional[int],
        total_goals: Optional[int],
        goal_completion_rate: Optional[float],
        fallback_goal_subscore: float,
    ) -> float:
        """Component 4 (15%): Explicit task completion rate or fallback to study-goal ratio."""
        if goal_completion_rate is not None:
            return 100.0 * _clip_unit(goal_completion_rate)
        if total_goals is not None and total_goals > 0:
            done = max(0, int(completed_goals or 0))
            return 100.0 * _clip_unit(done / float(total_goals))
        return max(0.0, min(100.0, float(fallback_goal_subscore)))

    def calculate(self, metrics: FocusMetricsInput) -> FocusScoreResult:
        """Evaluate all 4 sub-scores and return bounded composite Focus Score."""
        s_goal = self.compute_goal_achievement_subscore(
            metrics.study_minutes, metrics.target_study_minutes
        )
        s_deep = self.compute_deep_continuity_subscore(
            avg_focus_session_minutes=metrics.avg_focus_session_minutes,
            session_durations_min=metrics.session_durations_min,
        )
        s_purity = self.compute_interruption_purity_subscore(
            study_minutes=metrics.study_minutes,
            context_switches=metrics.context_switches,
            social_media_minutes=metrics.social_media_minutes,
            multitasking_overlap_minutes=metrics.multitasking_overlap_minutes,
        )
        s_tasks = self.compute_daily_goal_completion_subscore(
            completed_goals=metrics.completed_goals,
            total_goals=metrics.total_goals,
            goal_completion_rate=metrics.goal_completion_rate,
            fallback_goal_subscore=s_goal,
        )

        w1, w2, w3, w4 = self.weights
        contributions = {
            "goal_achievement": w1 * s_goal,
            "deep_continuity": w2 * s_deep,
            "interruption_purity": w3 * s_purity,
            "daily_goal_completion": w4 * s_tasks,
        }
        raw_total = sum(contributions.values())
        final_score = max(0.0, min(100.0, raw_total))

        return FocusScoreResult(
            focus_score=final_score,
            qualitative_band=classify_focus_band(final_score),
            goal_achievement_subscore=s_goal,
            deep_continuity_subscore=s_deep,
            interruption_purity_subscore=s_purity,
            daily_goal_completion_subscore=s_tasks,
            weights=self.weights,
            weighted_contributions=contributions,
        )


class PersonalizedFocusWeightFitter:
    """Bayesian-shrunk constrained regression fitting personal Focus weights on user ratings.

    Solves:
        min_w (1/N) ||X w - y||_2^2 + lambda_prior * ||w - w_prior||_2^2
        subject to sum(w) == 1, w_i >= min_weight
    """

    def __init__(
        self,
        prior_weights: Tuple[float, float, float, float] = DEFAULT_FOCUS_WEIGHTS,
        prior_strength: float = 2500.0,
        min_weight: float = 0.05,
        min_samples_for_adaptation: int = 5,
    ) -> None:
        self.prior_weights = np.asarray(prior_weights, dtype=np.float64)
        self.prior_weights = self.prior_weights / np.sum(self.prior_weights)
        self.prior_strength = float(prior_strength)
        self.min_weight = float(min_weight)
        self.min_samples_for_adaptation = int(min_samples_for_adaptation)

    def fit_weights(
        self,
        subscore_matrix: Sequence[Sequence[float]],
        user_self_ratings: Sequence[float],
    ) -> Tuple[float, float, float, float]:
        """Fit personalized `(w1, w2, w3, w4)` from historical sub-scores & self-ratings."""
        x_mat = np.asarray(subscore_matrix, dtype=np.float64)
        y_vec = np.asarray(user_self_ratings, dtype=np.float64)

        if x_mat.ndim != 2 or x_mat.shape[1] != 4:
            raise ValueError("subscore_matrix must have shape (N, 4).")
        if y_vec.ndim != 1 or len(y_vec) != x_mat.shape[0]:
            raise ValueError("user_self_ratings must have length N matching subscore_matrix.")

        n_samples = x_mat.shape[0]
        if n_samples < self.min_samples_for_adaptation:
            return (
                float(self.prior_weights[0]),
                float(self.prior_weights[1]),
                float(self.prior_weights[2]),
                float(self.prior_weights[3]),
            )

        # Auto-rescale 1..5 Likert ratings onto 0..100 if user rated on a 5-point scale
        if float(np.max(y_vec)) <= 5.0 and float(np.min(y_vec)) >= 1.0:
            y_scaled = (y_vec - 1.0) * 25.0
        else:
            y_scaled = np.clip(y_vec, 0.0, 100.0)

        # Closed-form Ridge normal equation anchored at prior_weights:
        # (X^T X + lambda * I) w = X^T y + lambda * w_prior
        xtx = x_mat.T @ x_mat
        reg = self.prior_strength * np.eye(4, dtype=np.float64)
        rhs = (x_mat.T @ y_scaled) + (self.prior_strength * self.prior_weights)
        w_unconstrained = np.linalg.solve(xtx + reg, rhs)

        w_projected = _project_onto_bounded_simplex(
            w_unconstrained, min_weight=self.min_weight
        )
        return (
            float(w_projected[0]),
            float(w_projected[1]),
            float(w_projected[2]),
            float(w_projected[3]),
        )


def compute_focus_score(
    study_minutes: float,
    target_study_minutes: float = 240.0,
    avg_focus_session_minutes: float = 0.0,
    context_switches: int = 0,
    social_media_minutes: float = 0.0,
    multitasking_overlap_minutes: float = 0.0,
    completed_goals: Optional[int] = None,
    total_goals: Optional[int] = None,
    goal_completion_rate: Optional[float] = None,
    weights: Tuple[float, float, float, float] = DEFAULT_FOCUS_WEIGHTS,
) -> FocusScoreResult:
    """Ergonomic functional entry point for dashboards, API handlers, and interactive simulators."""
    calc = FocusScoreCalculator(weights=weights)
    return calc.calculate(
        FocusMetricsInput(
            study_minutes=study_minutes,
            target_study_minutes=target_study_minutes,
            avg_focus_session_minutes=avg_focus_session_minutes,
            context_switches=context_switches,
            social_media_minutes=social_media_minutes,
            multitasking_overlap_minutes=multitasking_overlap_minutes,
            completed_goals=completed_goals,
            total_goals=total_goals,
            goal_completion_rate=goal_completion_rate,
        )
    )
