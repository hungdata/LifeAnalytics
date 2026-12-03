"""LifeAnalytics Pure-Web Intelligence Engine (Rule + OpenAI API + Mathematical Focus Score)."""

from ml_engine.analytics.web_stats import (
    build_7x24_study_heatmap,
    compute_peak_focus_window,
    summarize_web_behavior,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    OpenAIStudyCoach,
    classify_activity_rule_based,
    scrub_prompt_pii,
)
from ml_engine.scoring.focus_score import FocusScoreResult, calculate_focus_score

__all__ = [
    "OpenAIStudyCoach",
    "classify_activity_rule_based",
    "scrub_prompt_pii",
    "FocusScoreResult",
    "calculate_focus_score",
    "build_7x24_study_heatmap",
    "compute_peak_focus_window",
    "summarize_web_behavior",
    "generate_non_causal_insights",
]
