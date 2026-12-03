"""Unit test suite for `ml_engine` (Domain 2 — Machine Learning, NLP & Focus Scoring).

All fixtures use minimal, explicitly named mathematical/linguistic unit-test inputs
(`unit_test_*`) with zero personal or user profile records.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pytest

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
    FeedbackSample,
    SemanticEmbeddingClassifier,
    TfidfLinearClassifier,
)
from ml_engine.insights.insight_generator import (
    MANDATORY_NON_CAUSAL_DISCLAIMER_VI,
    InsightGenerator,
)
from ml_engine.scoring.focus_score import (
    FocusMetricsInput,
    FocusScoreCalculator,
    PersonalizedFocusWeightFitter,
    compute_focus_score,
)


def test_tier1_rule_based_matching_bilingual() -> None:
    classifier = ActivityClassifier()

    unit_test_tier1_cases = [
        ("Google Chrome", "Machine Learning Specialization", "https://www.coursera.org/learn/ml", {"Education"}),
        ("VS Code", "activity_classifier.py - LifeAnalytics", "", {"Coding"}),
        ("Google Chrome", "Apache Kafka Documentation - Consumer Configs", "https://kafka.apache.org/documentation/", {"Education", "Coding"}),
        ("Google Chrome", "Bảng tin", "https://www.facebook.com/", {"Social Media"}),
        ("TikTok", "For You Feed", "", {"Social Media"}),
        ("Preview", "Giáo trình Giải tích 1 - Ôn thi cuối kỳ.pdf", "", {"Education"}),
        ("Notion", "Sprint Planning Week 4", "https://www.notion.so/workspace", {"Productivity"}),
        ("Netflix", "Stranger Things", "https://www.netflix.com/watch/123", {"Entertainment"}),
    ]

    for app, title, url, allowed_cats in unit_test_tier1_cases:
        result = classifier.classify(app=app, title=title, url=url)
        assert result.category in VALID_CATEGORIES
        assert result.category in allowed_cats, f"Unexpected {result} for {(app, title, url)}"
        assert result.tier == "tier1_rule"
        assert 0.85 <= result.confidence <= 1.0


def test_tier2_tfidf_logreg_and_incremental_retraining() -> None:
    tier2 = TfidfLinearClassifier(confidence_threshold=0.50)

    res_edu = tier2.predict(
        app="Arc",
        title="Ôn tập xác suất thống kê và kiểm định giả thuyết toán học",
        url="",
    )
    assert res_edu.category == "Education"
    assert res_edu.tier == "tier2_tfidf_lr"

    res_code = tier2.predict(
        app="Terminal",
        title="implement binary search tree algorithm in python pytest",
        url="",
    )
    assert res_code.category == "Coding"

    # Retrain Tier 2 with user-labeled feedback for an ambiguous internal lab portal name
    unit_test_feedback = [
        FeedbackSample(
            app="Browser",
            title="ZetaBench Custom FPGA Waveform Synthesis Runner",
            url="https://internal-lab.example.edu/zetabench",
            corrected_category="Coding",
        ),
        FeedbackSample(
            app="Browser",
            title="ZetaBench Verilog Simulation Timing Analyzer",
            url="https://internal-lab.example.edu/zetabench",
            corrected_category="Coding",
        ),
    ]
    tier2.retrain_with_feedback(unit_test_feedback, feedback_weight=5.0)
    res_adapted = tier2.predict(
        app="Browser",
        title="ZetaBench Custom FPGA Waveform Runner",
        url="https://internal-lab.example.edu/zetabench",
    )
    assert res_adapted.category == "Coding"
    assert res_adapted.confidence > 0.45


def test_tier3_semantic_embedding_disambiguates_multi_intent_chatgpt() -> None:
    # 1. Verify default zero-network fallback on multi-intent ChatGPT titles
    classifier = ActivityClassifier()

    res_algo = classifier.classify(
        app="Google Chrome",
        title="ChatGPT - Giải thích thuật toán quy hoạch động",
        url="https://chatgpt.com/c/unit-test-1",
    )
    assert res_algo.category == "Education"
    assert res_algo.tier in {"tier2_tfidf_lr", "tier3_embedding"}

    res_travel = classifier.classify(
        app="Google Chrome",
        title="ChatGPT - Lên kế hoạch du lịch lịch trình nghỉ dưỡng",
        url="https://chatgpt.com/c/unit-test-2",
    )
    assert res_travel.category == "Personal"
    assert res_travel.tier in {"tier2_tfidf_lr", "tier3_embedding"}

    # 2. Verify direct Tier 3 pluggable dense embedding interface
    def unit_test_dense_encoder(texts: Sequence[str]) -> np.ndarray:
        vecs = []
        for text in texts:
            t = text.lower()
            v = np.array(
                [
                    1.0 if ("thuật toán" in t or "algorithm" in t or "bài giảng" in t) else 0.05,
                    1.0 if ("sửa lỗi bug" in t or "typescript" in t) else 0.05,
                    1.0 if ("mạng xã hội" in t or "newsfeed" in t) else 0.05,
                    1.0 if ("xem phim" in t or "esports" in t) else 0.05,
                    1.0 if ("du lịch" in t or "travel" in t or "chi tiêu" in t) else 0.05,
                    1.0 if ("lịch họp" in t or "roadmap" in t) else 0.05,
                    0.1,
                ],
                dtype=np.float64,
            )
            vecs.append(v)
        return np.vstack(vecs)

    pluggable_tier3 = SemanticEmbeddingClassifier(embedding_fn=unit_test_dense_encoder)
    assert pluggable_tier3.backend_name == "custom_embedding_fn"
    t3_edu = pluggable_tier3.classify(
        app="ChatGPT", title="ChatGPT - Giải thích thuật toán", url="https://chatgpt.com"
    )
    t3_personal = pluggable_tier3.classify(
        app="ChatGPT", title="ChatGPT - Lên kế hoạch du lịch", url="https://chatgpt.com"
    )
    assert t3_edu.category == "Education"
    assert t3_edu.tier == "tier3_embedding"
    assert t3_personal.category == "Personal"
    assert t3_personal.tier == "tier3_embedding"


def test_personalized_feedback_override_priority() -> None:
    classifier = ActivityClassifier()

    # Before feedback, facebook.com group URL matches Tier 1 Social Media
    initial = classifier.classify(
        app="Google Chrome",
        title="CLB Nghiên cứu Học máy & Toán ứng dụng",
        url="https://www.facebook.com/groups/ml-study-unit-test",
    )
    assert initial.category == "Social Media"

    # User overrides this exact study group page as Education
    classifier.record_feedback(
        app="Google Chrome",
        title="CLB Nghiên cứu Học máy & Toán ứng dụng",
        url="https://www.facebook.com/groups/ml-study-unit-test",
        corrected_category="Education",
        predicted_category=initial.category,
    )

    overridden = classifier.classify(
        app="Google Chrome",
        title="CLB Nghiên cứu Học máy & Toán ứng dụng",
        url="https://www.facebook.com/groups/ml-study-unit-test",
    )
    assert overridden.category == "Education"
    assert overridden.tier == "feedback_override"
    assert overridden.confidence == pytest.approx(1.0)


def test_focus_score_bounds_and_qualitative_bands() -> None:
    calc = FocusScoreCalculator()

    # Extreme zero / distracted case -> bounded >= 0 and "Cần cải thiện"
    low_res = calc.calculate(
        FocusMetricsInput(
            study_minutes=0.0,
            target_study_minutes=240.0,
            avg_focus_session_minutes=0.0,
            context_switches=60,
            social_media_minutes=300.0,
            multitasking_overlap_minutes=60.0,
            completed_goals=0,
            total_goals=5,
        )
    )
    assert 0.0 <= low_res.focus_score < 45.0
    assert low_res.qualitative_band == "Cần cải thiện"

    # Ideal deep-focus day -> bounded <= 100 and "Xuất sắc"
    high_res = calc.calculate(
        FocusMetricsInput(
            study_minutes=300.0,
            target_study_minutes=240.0,
            avg_focus_session_minutes=65.0,
            context_switches=2,
            social_media_minutes=5.0,
            multitasking_overlap_minutes=0.0,
            completed_goals=5,
            total_goals=5,
        )
    )
    assert 80.0 <= high_res.focus_score <= 100.0
    assert high_res.qualitative_band == "Xuất sắc"

    # Moderate day -> "Khá tốt" or "Trung bình"
    mid_res = compute_focus_score(
        study_minutes=150.0,
        target_study_minutes=240.0,
        avg_focus_session_minutes=25.0,
        context_switches=12,
        social_media_minutes=60.0,
        completed_goals=3,
        total_goals=5,
    )
    assert 45.0 <= mid_res.focus_score < 80.0
    assert mid_res.qualitative_band in {"Trung bình", "Khá tốt"}


def test_focus_score_monotonic_properties() -> None:
    calc = FocusScoreCalculator()

    # 1. Monotonically increasing with study_minutes (up to target)
    s_60 = calc.calculate(FocusMetricsInput(study_minutes=60, target_study_minutes=240, avg_focus_session_minutes=30)).focus_score
    s_180 = calc.calculate(FocusMetricsInput(study_minutes=180, target_study_minutes=240, avg_focus_session_minutes=30)).focus_score
    assert s_180 > s_60

    # 2. Monotonically increasing with avg_focus_session_minutes
    c_10 = calc.calculate(FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=10)).focus_score
    c_50 = calc.calculate(FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=50)).focus_score
    assert c_50 > c_10

    # 3. Strictly decreasing with interruptions, social media, and cross-device overlap
    clean = calc.calculate(
        FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=40, context_switches=2, social_media_minutes=10, multitasking_overlap_minutes=0)
    ).focus_score
    noisy_switches = calc.calculate(
        FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=40, context_switches=35, social_media_minutes=10, multitasking_overlap_minutes=0)
    ).focus_score
    noisy_social = calc.calculate(
        FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=40, context_switches=2, social_media_minutes=180, multitasking_overlap_minutes=0)
    ).focus_score
    noisy_overlap = calc.calculate(
        FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=40, context_switches=2, social_media_minutes=10, multitasking_overlap_minutes=60)
    ).focus_score
    assert clean > noisy_switches
    assert clean > noisy_social
    assert clean > noisy_overlap

    # 4. Monotonically increasing with daily goal completion
    g_low = calc.calculate(FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=30, completed_goals=1, total_goals=5)).focus_score
    g_high = calc.calculate(FocusMetricsInput(study_minutes=180, avg_focus_session_minutes=30, completed_goals=5, total_goals=5)).focus_score
    assert g_high > g_low


def test_personalized_focus_weight_fitter_simplex_constraints() -> None:
    fitter = PersonalizedFocusWeightFitter(prior_strength=500.0, min_weight=0.05)

    rng = np.random.default_rng(42)
    unit_test_subscores = rng.uniform(20.0, 95.0, size=(25, 4))
    # Synthetic ground-truth weight vector heavily favoring Deep Continuity (index 1)
    true_w = np.array([0.20, 0.55, 0.15, 0.10])
    unit_test_ratings = unit_test_subscores @ true_w

    learned_w = fitter.fit_weights(unit_test_subscores.tolist(), unit_test_ratings.tolist())
    assert len(learned_w) == 4
    assert sum(learned_w) == pytest.approx(1.0, abs=1e-6)
    assert all(w >= 0.05 - 1e-9 for w in learned_w)
    # Learned continuity weight (index 1) should adapt upward above its 0.30 prior
    assert learned_w[1] > 0.35


def test_kmeans_day_archetype_clustering_and_anomaly_detection() -> None:
    # Columns: [productive_min, leisure_min, social_min, avg_session_min, switches, focus_score]
    unit_test_feature_matrix = np.array(
        [
            # 5 High-Study days
            [320, 30, 15, 55, 4, 88],
            [300, 40, 20, 50, 5, 85],
            [340, 25, 10, 60, 3, 91],
            [295, 35, 15, 48, 6, 84],
            [310, 30, 12, 52, 4, 87],
            # 5 Balanced days
            [180, 110, 55, 30, 12, 66],
            [170, 120, 60, 28, 14, 64],
            [190, 105, 50, 32, 11, 68],
            [175, 115, 58, 29, 13, 65],
            [185, 100, 48, 31, 12, 67],
            # 5 High-Entertainment days
            [35, 310, 190, 10, 38, 26],
            [25, 340, 210, 8, 42, 22],
            [40, 295, 180, 12, 35, 29],
            [30, 325, 200, 9, 40, 24],
            [20, 360, 220, 7, 45, 20],
        ],
        dtype=np.float64,
    )

    clusterer = DayArchetypeClusterer(n_clusters=3, random_state=42)
    report = clusterer.fit_predict_matrix(unit_test_feature_matrix)

    assert report.n_clusters == 3
    assert report.silhouette is not None and report.silhouette > 0.60
    assert all(arch == "High-Study" for arch in report.archetypes_per_day[0:5])
    assert all(arch == "Balanced" for arch in report.archetypes_per_day[5:10])
    assert all(arch == "High-Entertainment" for arch in report.archetypes_per_day[10:15])

    # Add 1 extreme anomalous burnout/binge row and verify Isolation Forest detects it
    unit_test_with_outlier = np.vstack(
        [unit_test_feature_matrix, np.array([[5, 780, 620, 2, 140, 5]], dtype=np.float64)]
    )
    detector = BehavioralAnomalyDetector(contamination=0.10, random_state=42)
    anomalies = detector.detect(unit_test_with_outlier)
    assert anomalies[-1].is_anomaly is True


def test_study_heatmap_cross_hour_splitting_and_stats() -> None:
    aggregator = StudyHeatmapAggregator(tz_name="Asia/Ho_Chi_Minh")
    # 2026-12-01 12:30 UTC == 2026-12-01 19:30 Asia/Ho_Chi_Minh (Tuesday -> weekday=1)
    # Duration 90 minutes -> 19:30..20:00 (30m in hour 19) + 20:00..21:00 (60m in hour 20)
    unit_test_events = [
        {
            "start_ts": "2026-12-01T12:30:00Z",
            "end_ts": "2026-12-01T14:00:00Z",
            "category": "Education",
            "is_afk": False,
        },
        {
            "start_ts": "2026-12-01T14:00:00Z",
            "end_ts": "2026-12-01T15:00:00Z",
            "category": "Coding",
            "is_afk": True,  # AFK event must be ignored
        },
    ]

    heatmap = aggregator.compute_heatmap(unit_test_events)
    matrix = np.asarray(heatmap["matrix_minutes"])
    assert matrix.shape == (7, 24)
    assert matrix[1, 19] == pytest.approx(30.0)
    assert matrix[1, 20] == pytest.approx(60.0)
    assert heatmap["peak_hour"] == 20
    assert heatmap["peak_2h_total_minutes"] == pytest.approx(90.0)

    # Verify Spearman negative correlation & MTTD calculation
    unit_test_social = [10, 20, 30, 45, 60, 90, 120, 150, 180, 210]
    unit_test_study = [300, 285, 260, 240, 210, 175, 140, 110, 80, 50]
    corr = BehavioralStatsAnalyzer.spearman_correlation(unit_test_social, unit_test_study)
    assert corr["rho"] < -0.95
    assert corr["significant_at_005"] is True

    mttd = BehavioralStatsAnalyzer.compute_mean_time_to_distraction(
        [
            {"category": "Coding", "duration_sec": 1800, "is_afk": False},
            {"category": "Education", "duration_sec": 900, "is_afk": False},
            {"category": "Social Media", "duration_sec": 300, "is_afk": False},
            {"category": "Coding", "duration_sec": 900, "is_afk": False},
            {"category": "Entertainment", "duration_sec": 600, "is_afk": False},
        ]
    )
    # Streak 1 = 45m, Streak 2 = 15m -> mean = 30m
    assert mttd["mttd_minutes"] == pytest.approx(30.0)
    assert mttd["distraction_transitions"] == pytest.approx(2.0)


def test_insight_generator_and_non_causality_guardrails() -> None:
    unit_test_daily_summaries = [
        {"date": f"2026-11-{day:02d}", "study_minutes": 260 - day * 12, "coding_minutes": 40, "social_media_minutes": 20 + day * 15, "multitasking_overlap_minutes": 12.0}
        for day in range(1, 11)
    ]
    x_mat, dates, names = extract_daily_feature_matrix(unit_test_daily_summaries)
    assert x_mat.shape == (10, len(names))
    assert len(dates) == 10

    gen = InsightGenerator(min_days_for_correlation=7)
    cards = gen.generate_from_summaries(unit_test_daily_summaries)
    assert len(cards) >= 2
    for card in cards:
        assert card.disclaimer_vi == MANDATORY_NON_CAUSAL_DISCLAIMER_VI
        _, compliant = gen.validate_and_enforce_non_causality(card.body_vi)
        assert compliant is True

    # Ensure causal claim is flagged by guardrail validator
    bad_text = "Việc dùng mạng xã hội là nguyên nhân trực tiếp giảm điểm thi của bạn."
    enforced_text, is_valid = gen.validate_and_enforce_non_causality(bad_text)
    assert is_valid is False
    assert "Correlation != Causation" in enforced_text
