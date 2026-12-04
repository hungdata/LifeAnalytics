"""LifeAnalytics RescueTime AI Engine (5-Level Productivity Pulse + Focus Score + OpenAI Coach)."""

from ml_engine.analytics.web_stats import (
    build_7x24_study_heatmap,
    compute_peak_focus_window,
    summarize_web_behavior,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    DEFAULT_BLOCKED_APPS,
    DEFAULT_BLOCKED_DOMAINS,
    LEVEL_LABELS,
    LEVEL_WEIGHTS,
    OpenAIStudyCoach,
    classify_activity_rule_based,
    classify_rescuetime_activity,
    scrub_prompt_pii,
)
from ml_engine.scoring.focus_score import (
    FocusScoreResult,
    calculate_focus_score,
    calculate_productivity_pulse,
)

__all__ = [
    "DEFAULT_BLOCKED_APPS",
    "DEFAULT_BLOCKED_DOMAINS",
    "LEVEL_LABELS",
    "LEVEL_WEIGHTS",
    "OpenAIStudyCoach",
    "classify_activity_rule_based",
    "classify_rescuetime_activity",
    "scrub_prompt_pii",
    "FocusScoreResult",
    "calculate_focus_score",
    "calculate_productivity_pulse",
    "build_7x24_study_heatmap",
    "compute_peak_focus_window",
    "summarize_web_behavior",
    "generate_non_causal_insights",
]
