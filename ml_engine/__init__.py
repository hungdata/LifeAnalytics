"""LifeAnalytics Machine Learning, NLP & Behavioral Scoring Engine (Domain 2 — Ming).

Provides:
- 3-Tier Activity Classification + Personalized Feedback Engine (`ml_engine.classifier.activity_classifier`)
- Mathematical Focus Score (0–100) & Personalized Weight Fitter (`ml_engine.scoring.focus_score`)
- Behavioral Clustering, Isolation Forest Anomaly Detection & 7x24 Study Heatmap (`ml_engine.analytics.behavioral_clustering`)
- Evidence-Grounded Non-Causal Insight Generator (`ml_engine.insights.insight_generator`)
"""

from ml_engine.analytics.behavioral_clustering import (
    BehavioralAnomalyDetector,
    BehavioralStatsAnalyzer,
    DayArchetypeClusterer,
    StudyHeatmapAggregator,
    extract_daily_feature_matrix,
)
from ml_engine.classifier.activity_classifier import (
    VALID_CATEGORIES,
    ActivityClassifier,
    ClassificationResult,
    FeedbackSample,
    FeedbackStore,
    RuleBasedMatcher,
    SemanticEmbeddingClassifier,
    TfidfLinearClassifier,
)
from ml_engine.insights.insight_generator import (
    MANDATORY_NON_CAUSAL_DISCLAIMER_VI,
    InsightCard,
    InsightGenerator,
)
from ml_engine.scoring.focus_score import (
    DEFAULT_FOCUS_WEIGHTS,
    FocusMetricsInput,
    FocusScoreCalculator,
    FocusScoreResult,
    PersonalizedFocusWeightFitter,
)

__all__ = [
    "VALID_CATEGORIES",
    "ActivityClassifier",
    "ClassificationResult",
    "FeedbackSample",
    "FeedbackStore",
    "RuleBasedMatcher",
    "TfidfLinearClassifier",
    "SemanticEmbeddingClassifier",
    "DEFAULT_FOCUS_WEIGHTS",
    "FocusMetricsInput",
    "FocusScoreCalculator",
    "FocusScoreResult",
    "PersonalizedFocusWeightFitter",
    "extract_daily_feature_matrix",
    "DayArchetypeClusterer",
    "BehavioralAnomalyDetector",
    "StudyHeatmapAggregator",
    "BehavioralStatsAnalyzer",
    "MANDATORY_NON_CAUSAL_DISCLAIMER_VI",
    "InsightCard",
    "InsightGenerator",
]
