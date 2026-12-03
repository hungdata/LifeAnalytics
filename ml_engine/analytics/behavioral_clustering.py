"""Behavioral Analytics, Day-Archetype Clustering, Anomaly Detection & 7x24 Heatmap.

Provides:
- `extract_daily_feature_matrix`: Converts daily behavioral summaries into ML feature matrices.
- `DayArchetypeClusterer`: K-Means day-archetype discovery (`High-Study`, `Balanced`,
  `High-Entertainment`, `Light-Activity`) with automatic centroid interpretation & Silhouette scoring.
- `BehavioralAnomalyDetector`: Isolation Forest outlier detection with feature-level z-score attribution.
- `StudyHeatmapAggregator`: Exact cross-hour boundary splitting into a `7 x 24` `(weekday, hour)` matrix
  and contiguous Peak Study Window detection.
- `BehavioralStatsAnalyzer`: Spearman rank correlation, Mann-Whitney U test, OLS trend slope,
  and Mean Time-to-Distraction (MTTD) calculator.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

DEFAULT_DAILY_FEATURE_NAMES: Tuple[str, ...] = (
    "productive_minutes",
    "leisure_minutes",
    "social_media_minutes",
    "avg_focus_session_minutes",
    "context_switches",
    "focus_score",
)

STUDY_CATEGORIES: frozenset[str] = frozenset({"Education", "Coding"})
PRODUCTIVE_CATEGORIES: frozenset[str] = frozenset(
    {"Education", "Coding", "Productivity"}
)
DISTRACTION_CATEGORIES: frozenset[str] = frozenset(
    {"Social Media", "Entertainment"}
)


def extract_daily_feature_matrix(
    daily_summaries: Sequence[Dict[str, Any]],
) -> Tuple[np.ndarray, List[str], Tuple[str, ...]]:
    """Extract `(N, 6)` numerical feature matrix and ordered date labels from daily summaries."""
    if not daily_summaries:
        return (
            np.empty((0, len(DEFAULT_DAILY_FEATURE_NAMES)), dtype=np.float64),
            [],
            DEFAULT_DAILY_FEATURE_NAMES,
        )

    rows: List[List[float]] = []
    dates: List[str] = []
    for idx, day in enumerate(daily_summaries):
        date_label = str(day.get("date") or day.get("metric_date") or f"day_{idx}")
        dates.append(date_label)

        if "productive_minutes" in day:
            productive_min = float(day["productive_minutes"])
        else:
            productive_min = (
                float(day.get("study_minutes", 0.0))
                + float(day.get("coding_minutes", 0.0))
                + float(day.get("productivity_minutes", 0.0))
            )

        social_min = float(day.get("social_media_minutes", 0.0))
        ent_min = float(day.get("entertainment_minutes", 0.0))
        leisure_min = float(day.get("leisure_minutes", social_min + ent_min))
        avg_session = float(day.get("avg_focus_session_minutes", 0.0))
        switches = float(day.get("context_switches", 0.0))
        focus_score = float(day.get("focus_score", 50.0))

        rows.append(
            [
                max(0.0, productive_min),
                max(0.0, leisure_min),
                max(0.0, social_min),
                max(0.0, avg_session),
                max(0.0, switches),
                max(0.0, min(100.0, focus_score)),
            ]
        )

    return (
        np.asarray(rows, dtype=np.float64),
        dates,
        DEFAULT_DAILY_FEATURE_NAMES,
    )


@dataclass(frozen=True)
class ClusterCentroidProfile:
    """Interpreted behavioral profile for a single K-Means centroid."""

    cluster_id: int
    archetype: str
    description_vi: str
    day_count: int
    centroid_values: Dict[str, float]


@dataclass(frozen=True)
class ClusteringReport:
    """Structured output of `DayArchetypeClusterer`."""

    n_clusters: int
    labels: List[int]
    archetypes_per_day: List[str]
    silhouette: Optional[float]
    centroid_profiles: List[ClusterCentroidProfile] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "n_clusters": self.n_clusters,
            "labels": list(self.labels),
            "archetypes_per_day": list(self.archetypes_per_day),
            "silhouette": round(self.silhouette, 4) if self.silhouette is not None else None,
            "centroid_profiles": [
                {
                    "cluster_id": p.cluster_id,
                    "archetype": p.archetype,
                    "description_vi": p.description_vi,
                    "day_count": p.day_count,
                    "centroid_values": {
                        k: round(v, 2) for k, v in p.centroid_values.items()
                    },
                }
                for p in self.centroid_profiles
            ],
        }


class DayArchetypeClusterer:
    """Unsupervised K-Means clusterer discovering daily behavioral archetypes."""

    ARCHETYPE_DESCRIPTIONS_VI: Dict[str, str] = {
        "High-Study": "Ngày tập trung học tập & làm việc sâu (High-Study / Deep Focus)",
        "Balanced": "Ngày cân bằng giữa học tập và nghỉ ngơi (Balanced Routine)",
        "High-Entertainment": "Ngày thiên về giải trí & mạng xã hội (High-Entertainment / Distracted)",
        "Light-Activity": "Ngày ít sử dụng thiết bị / nghỉ ngơi phục hồi (Light-Activity)",
    }

    def __init__(
        self,
        n_clusters: int = 3,
        auto_k: bool = False,
        candidate_k: Tuple[int, ...] = (2, 3, 4),
        random_state: int = 42,
    ) -> None:
        self.n_clusters = max(2, int(n_clusters))
        self.auto_k = bool(auto_k)
        self.candidate_k = candidate_k
        self.random_state = int(random_state)
        self._scaler = StandardScaler()
        self._kmeans: Optional[KMeans] = None
        self._cluster_to_archetype: Dict[int, str] = {}

    def _select_best_k(self, x_scaled: np.ndarray) -> int:
        n_samples = x_scaled.shape[0]
        if not self.auto_k:
            return min(self.n_clusters, max(1, n_samples))

        best_k = min(self.n_clusters, max(1, n_samples))
        best_score = -2.0
        for k in self.candidate_k:
            if k < 2 or k >= n_samples:
                continue
            km = KMeans(n_clusters=k, n_init=10, random_state=self.random_state)
            labels = km.fit_predict(x_scaled)
            if len(set(labels)) < 2:
                continue
            score = float(silhouette_score(x_scaled, labels))
            if score > best_score:
                best_score = score
                best_k = k
        return best_k

    def _interpret_centroids(
        self,
        centroids_orig: np.ndarray,
        feature_names: Sequence[str],
    ) -> Dict[int, str]:
        """Deterministically assign semantic archetypes to K-Means centroids."""
        k = centroids_orig.shape[0]
        name_to_idx = {name: i for i, name in enumerate(feature_names)}

        prod_idx = name_to_idx.get("productive_minutes", 0)
        leis_idx = name_to_idx.get(
            "leisure_minutes", min(1, centroids_orig.shape[1] - 1)
        )
        sess_idx = name_to_idx.get("avg_focus_session_minutes", -1)
        sw_idx = name_to_idx.get("context_switches", -1)

        # Compute net focus dominance score for each cluster centroid
        dominance_scores: List[Tuple[float, int]] = []
        total_activity: List[Tuple[float, int]] = []
        for cid in range(k):
            row = centroids_orig[cid]
            prod_val = float(row[prod_idx])
            leis_val = float(row[leis_idx]) if leis_idx != prod_idx else 0.0
            sess_val = float(row[sess_idx]) if sess_idx >= 0 else 0.0
            sw_val = float(row[sw_idx]) if sw_idx >= 0 else 0.0

            net_signal = (
                prod_val
                - 0.90 * leis_val
                + 1.50 * sess_val
                - 1.00 * sw_val
            )
            dominance_scores.append((net_signal, cid))
            total_activity.append((prod_val + leis_val, cid))

        dominance_scores.sort(key=lambda item: item[0], reverse=True)
        mapping: Dict[int, str] = {}

        if k == 1:
            mapping[0] = "Balanced"
        elif k == 2:
            mapping[dominance_scores[0][1]] = "High-Study"
            mapping[dominance_scores[1][1]] = "High-Entertainment"
        elif k == 3:
            mapping[dominance_scores[0][1]] = "High-Study"
            mapping[dominance_scores[1][1]] = "Balanced"
            mapping[dominance_scores[2][1]] = "High-Entertainment"
        else:
            # For k >= 4, detect lowest overall screen-time cluster as Light-Activity
            lightest_cid = min(total_activity, key=lambda item: item[0])[1]
            remaining = [cid for _, cid in dominance_scores if cid != lightest_cid]
            mapping[lightest_cid] = "Light-Activity"
            if remaining:
                mapping[remaining[0]] = "High-Study"
            if len(remaining) >= 2:
                mapping[remaining[-1]] = "High-Entertainment"
            for mid_cid in remaining[1:-1]:
                mapping[mid_cid] = "Balanced"

        return mapping

    def fit_predict_matrix(
        self,
        feature_matrix: np.ndarray,
        feature_names: Sequence[str] = DEFAULT_DAILY_FEATURE_NAMES,
    ) -> ClusteringReport:
        """Fit K-Means on a `(N, D)` daily feature matrix and return interpreted archetypes."""
        x_mat = np.asarray(feature_matrix, dtype=np.float64)
        if x_mat.ndim != 2 or x_mat.shape[0] == 0:
            raise ValueError("feature_matrix must be a non-empty 2D array.")

        n_samples = x_mat.shape[0]
        if n_samples == 1:
            profile = ClusterCentroidProfile(
                cluster_id=0,
                archetype="Balanced",
                description_vi=self.ARCHETYPE_DESCRIPTIONS_VI["Balanced"],
                day_count=1,
                centroid_values={
                    name: float(x_mat[0, i])
                    for i, name in enumerate(feature_names[: x_mat.shape[1]])
                },
            )
            return ClusteringReport(
                n_clusters=1,
                labels=[0],
                archetypes_per_day=["Balanced"],
                silhouette=None,
                centroid_profiles=[profile],
            )

        x_scaled = self._scaler.fit_transform(x_mat)
        k = self._select_best_k(x_scaled)
        self._kmeans = KMeans(
            n_clusters=k, n_init=10, random_state=self.random_state
        )
        raw_labels = self._kmeans.fit_predict(x_scaled)
        centroids_orig = self._scaler.inverse_transform(self._kmeans.cluster_centers_)

        effective_names = list(feature_names[: x_mat.shape[1]])
        while len(effective_names) < x_mat.shape[1]:
            effective_names.append(f"feature_{len(effective_names)}")

        self._cluster_to_archetype = self._interpret_centroids(
            centroids_orig, effective_names
        )

        sil_score: Optional[float] = None
        if 2 <= len(set(raw_labels)) < n_samples:
            sil_score = float(silhouette_score(x_scaled, raw_labels))

        labels_list = [int(lbl) for lbl in raw_labels]
        archetypes_per_day = [
            self._cluster_to_archetype[lbl] for lbl in labels_list
        ]

        profiles: List[ClusterCentroidProfile] = []
        for cid in range(k):
            arch = self._cluster_to_archetype[cid]
            count = int(sum(1 for lbl in labels_list if lbl == cid))
            c_vals = {
                effective_names[i]: float(centroids_orig[cid, i])
                for i in range(x_mat.shape[1])
            }
            profiles.append(
                ClusterCentroidProfile(
                    cluster_id=cid,
                    archetype=arch,
                    description_vi=self.ARCHETYPE_DESCRIPTIONS_VI.get(arch, arch),
                    day_count=count,
                    centroid_values=c_vals,
                )
            )

        return ClusteringReport(
            n_clusters=k,
            labels=labels_list,
            archetypes_per_day=archetypes_per_day,
            silhouette=sil_score,
            centroid_profiles=profiles,
        )

    def fit_predict_summaries(
        self, daily_summaries: Sequence[Dict[str, Any]]
    ) -> ClusteringReport:
        """Convenience wrapper extracting features from daily summaries before K-Means."""
        x_mat, _, feat_names = extract_daily_feature_matrix(daily_summaries)
        return self.fit_predict_matrix(x_mat, feature_names=feat_names)


@dataclass(frozen=True)
class AnomalyRecord:
    """Diagnostic record for a day evaluated by `BehavioralAnomalyDetector`."""

    index: int
    date: str
    is_anomaly: bool
    anomaly_score: float
    dominant_feature: str
    feature_z_score: float


class BehavioralAnomalyDetector:
    """Isolation Forest detector identifying unusual burnout/distraction/collapse days."""

    def __init__(
        self,
        contamination: float = 0.10,
        random_state: int = 42,
    ) -> None:
        self.contamination = max(0.01, min(0.45, float(contamination)))
        self.random_state = int(random_state)

    def detect(
        self,
        feature_matrix: np.ndarray,
        dates: Optional[Sequence[str]] = None,
        feature_names: Sequence[str] = DEFAULT_DAILY_FEATURE_NAMES,
    ) -> List[AnomalyRecord]:
        """Run Isolation Forest and attribute anomalies to their highest-deviation feature."""
        x_mat = np.asarray(feature_matrix, dtype=np.float64)
        if x_mat.ndim != 2 or x_mat.shape[0] == 0:
            return []

        n_samples, n_features = x_mat.shape
        date_labels = (
            list(dates)
            if dates is not None and len(dates) == n_samples
            else [f"day_{i}" for i in range(n_samples)]
        )
        names = list(feature_names[:n_features])
        while len(names) < n_features:
            names.append(f"feature_{len(names)}")

        if n_samples < 5:
            return [
                AnomalyRecord(
                    index=i,
                    date=date_labels[i],
                    is_anomaly=False,
                    anomaly_score=0.0,
                    dominant_feature=names[0],
                    feature_z_score=0.0,
                )
                for i in range(n_samples)
            ]

        iso = IsolationForest(
            contamination=self.contamination,
            n_estimators=150,
            random_state=self.random_state,
        )
        preds = iso.fit_predict(x_mat)  # -1 for outlier, +1 for inlier
        decision_scores = -iso.score_samples(x_mat)  # higher = more anomalous

        # Robust median / MAD z-scores to explain WHY a day is anomalous
        medians = np.median(x_mat, axis=0)
        mad = np.median(np.abs(x_mat - medians), axis=0)
        scale = np.where(mad > 1e-6, 1.4826 * mad, np.std(x_mat, axis=0) + 1e-6)
        z_mat = (x_mat - medians) / scale

        records: List[AnomalyRecord] = []
        for i in range(n_samples):
            dom_idx = int(np.argmax(np.abs(z_mat[i])))
            records.append(
                AnomalyRecord(
                    index=i,
                    date=date_labels[i],
                    is_anomaly=bool(preds[i] == -1),
                    anomaly_score=float(decision_scores[i]),
                    dominant_feature=names[dom_idx],
                    feature_z_score=float(z_mat[i, dom_idx]),
                )
            )
        return records


class StudyHeatmapAggregator:
    """Aggregates normalized activity intervals into a `7 x 24` `(weekday, hour)` study matrix."""

    WEEKDAY_NAMES_VI: Tuple[str, ...] = (
        "Thứ Hai",
        "Thứ Ba",
        "Thứ Tư",
        "Thứ Năm",
        "Thứ Sáu",
        "Thứ Bảy",
        "Chủ Nhật",
    )

    def __init__(
        self,
        tz_name: str = "Asia/Ho_Chi_Minh",
        target_categories: Iterable[str] = STUDY_CATEGORIES,
    ) -> None:
        self.tz = ZoneInfo(tz_name)
        self.target_categories = frozenset(target_categories)

    @staticmethod
    def _parse_ts(ts: Any) -> datetime:
        if isinstance(ts, datetime):
            return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(float(ts), tz=timezone.utc)
        raw = str(ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    def compute_heatmap(
        self, events: Iterable[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Compute `7 x 24` matrix of total active minutes per `(weekday, hour)` slot."""
        grid_minutes = np.zeros((7, 24), dtype=np.float64)

        for ev in events:
            if ev.get("is_afk", False):
                continue
            cat = ev.get("category")
            if cat not in self.target_categories:
                continue

            start_raw = ev.get("start_ts") or ev.get("start_time")
            end_raw = ev.get("end_ts") or ev.get("end_time")
            if start_raw is None or end_raw is None:
                continue

            start_dt = self._parse_ts(start_raw).astimezone(self.tz)
            end_dt = self._parse_ts(end_raw).astimezone(self.tz)
            if end_dt <= start_dt:
                continue

            cursor = start_dt
            while cursor < end_dt:
                next_hour = cursor.replace(
                    minute=0, second=0, microsecond=0
                ) + timedelta(hours=1)
                segment_end = min(end_dt, next_hour)
                seg_minutes = (segment_end - cursor).total_seconds() / 60.0
                if seg_minutes > 0.0:
                    grid_minutes[cursor.weekday(), cursor.hour] += seg_minutes
                cursor = segment_end

        hourly_totals = np.sum(grid_minutes, axis=0)  # shape: (24,)
        peak_hour = int(np.argmax(hourly_totals)) if np.sum(hourly_totals) > 0 else 20

        # Find best contiguous 2-hour window (wrapping 23->0 avoided for clear daily scheduling)
        best_win_start = 20
        best_win_minutes = -1.0
        for h in range(23):
            win_sum = float(hourly_totals[h] + hourly_totals[h + 1])
            if win_sum > best_win_minutes:
                best_win_minutes = win_sum
                best_win_start = h

        weekday_mean = float(np.mean(np.sum(grid_minutes[:5, :], axis=1)))
        weekend_mean = float(np.mean(np.sum(grid_minutes[5:, :], axis=1)))

        return {
            "matrix_minutes": np.round(grid_minutes, 2).tolist(),
            "weekday_labels": list(self.WEEKDAY_NAMES_VI),
            "hourly_totals_minutes": np.round(hourly_totals, 2).tolist(),
            "peak_hour": peak_hour,
            "peak_2h_window": f"{best_win_start:02d}:00-{best_win_start + 2:02d}:00",
            "peak_2h_total_minutes": round(max(0.0, best_win_minutes), 2),
            "weekday_daily_avg_minutes": round(weekday_mean, 2),
            "weekend_daily_avg_minutes": round(weekend_mean, 2),
        }


class BehavioralStatsAnalyzer:
    """Non-parametric correlation, group comparison, trend slope & MTTD statistical engine."""

    @staticmethod
    def _rankdata(values: np.ndarray) -> np.ndarray:
        """Compute average-tie ranks (1-based) in pure NumPy."""
        n = len(values)
        order = np.argsort(values, kind="mergesort")
        ranks = np.empty(n, dtype=np.float64)
        i = 0
        while i < n:
            j = i
            while j + 1 < n and values[order[j + 1]] == values[order[i]]:
                j += 1
            avg_rank = 0.5 * (i + j) + 1.0
            ranks[order[i : j + 1]] = avg_rank
            i = j + 1
        return ranks

    @staticmethod
    def _normal_two_sided_pvalue(z_abs: float) -> float:
        return float(math.erfc(abs(z_abs) / math.sqrt(2.0)))

    @classmethod
    def spearman_correlation(
        cls, x: Sequence[float], y: Sequence[float]
    ) -> Dict[str, Any]:
        """Compute Spearman rank correlation `rho` and two-sided `p_value`."""
        x_arr = np.asarray(x, dtype=np.float64)
        y_arr = np.asarray(y, dtype=np.float64)
        if len(x_arr) != len(y_arr) or len(x_arr) < 3:
            return {
                "rho": 0.0,
                "p_value": 1.0,
                "n_samples": len(x_arr),
                "significant_at_005": False,
            }

        try:
            from scipy.stats import spearmanr  # type: ignore[import-untyped]

            res = spearmanr(x_arr, y_arr)
            rho = 0.0 if math.isnan(float(res.statistic)) else float(res.statistic)
            pval = 1.0 if math.isnan(float(res.pvalue)) else float(res.pvalue)
        except Exception:
            rx = cls._rankdata(x_arr)
            ry = cls._rankdata(y_arr)
            rx_c = rx - np.mean(rx)
            ry_c = ry - np.mean(ry)
            denom = float(np.linalg.norm(rx_c) * np.linalg.norm(ry_c))
            rho = float(np.dot(rx_c, ry_c) / denom) if denom > 1e-12 else 0.0
            rho = max(-1.0, min(1.0, rho))
            n = len(x_arr)
            if abs(rho) >= 0.999999:
                pval = 0.0
            else:
                # Fisher z / Student-t asymptotic approximation
                t_stat = abs(rho) * math.sqrt((n - 2.0) / max(1e-9, 1.0 - rho * rho))
                pval = cls._normal_two_sided_pvalue(t_stat)

        return {
            "rho": round(rho, 4),
            "p_value": round(pval, 6),
            "n_samples": int(len(x_arr)),
            "significant_at_005": bool(pval < 0.05),
        }

    @classmethod
    def mann_whitney_test(
        cls, group_a: Sequence[float], group_b: Sequence[float]
    ) -> Dict[str, Any]:
        """Non-parametric Mann-Whitney U test comparing two behavioral day groups."""
        a = np.asarray(group_a, dtype=np.float64)
        b = np.asarray(group_b, dtype=np.float64)
        n1, n2 = len(a), len(b)
        if n1 < 2 or n2 < 2:
            return {
                "u_statistic": 0.0,
                "p_value": 1.0,
                "median_a": float(np.median(a)) if n1 else 0.0,
                "median_b": float(np.median(b)) if n2 else 0.0,
                "significant_at_005": False,
            }

        try:
            from scipy.stats import mannwhitneyu  # type: ignore[import-untyped]

            res = mannwhitneyu(a, b, alternative="two-sided")
            u_stat = float(res.statistic)
            pval = float(res.pvalue)
        except Exception:
            combined = np.concatenate([a, b])
            ranks = cls._rankdata(combined)
            r1 = float(np.sum(ranks[:n1]))
            u1 = r1 - n1 * (n1 + 1.0) / 2.0
            mean_u = n1 * n2 / 2.0
            std_u = math.sqrt(n1 * n2 * (n1 + n2 + 1.0) / 12.0)
            z = (u1 - mean_u) / max(1e-9, std_u)
            u_stat = u1
            pval = cls._normal_two_sided_pvalue(z)

        return {
            "u_statistic": round(u_stat, 4),
            "p_value": round(pval, 6),
            "median_a": round(float(np.median(a)), 2),
            "median_b": round(float(np.median(b)), 2),
            "significant_at_005": bool(pval < 0.05),
        }

    @staticmethod
    def compute_linear_trend_slope(series: Sequence[float]) -> Dict[str, float]:
        """Fit OLS linear trend `y = slope * t + intercept` (change per day)."""
        y = np.asarray(series, dtype=np.float64)
        n = len(y)
        if n < 2:
            return {"slope_per_day": 0.0, "intercept": float(y[0]) if n == 1 else 0.0}
        t = np.arange(n, dtype=np.float64)
        t_c = t - np.mean(t)
        y_c = y - np.mean(y)
        denom = float(np.dot(t_c, t_c))
        slope = float(np.dot(t_c, y_c) / denom) if denom > 1e-12 else 0.0
        intercept = float(np.mean(y) - slope * np.mean(t))
        return {
            "slope_per_day": round(slope, 4),
            "intercept": round(intercept, 4),
        }

    @staticmethod
    def compute_mean_time_to_distraction(
        ordered_events: Sequence[Dict[str, Any]],
    ) -> Dict[str, float]:
        """Compute Mean Time-to-Distraction (MTTD, minutes) from continuous productive blocks."""
        streaks_min: List[float] = []
        current_productive_sec = 0.0
        in_productive = False

        for ev in ordered_events:
            if ev.get("is_afk", False):
                continue
            cat = str(ev.get("category", "Other"))
            dur_sec = max(0.0, float(ev.get("duration_sec", 0.0)))
            if cat in PRODUCTIVE_CATEGORIES:
                current_productive_sec += dur_sec
                in_productive = True
            elif cat in DISTRACTION_CATEGORIES and in_productive:
                streaks_min.append(current_productive_sec / 60.0)
                current_productive_sec = 0.0
                in_productive = False

        if not streaks_min:
            fallback_min = current_productive_sec / 60.0 if in_productive else 0.0
            return {
                "mttd_minutes": round(fallback_min, 2),
                "median_ttd_minutes": round(fallback_min, 2),
                "distraction_transitions": 0.0,
            }

        arr = np.asarray(streaks_min, dtype=np.float64)
        return {
            "mttd_minutes": round(float(np.mean(arr)), 2),
            "median_ttd_minutes": round(float(np.median(arr)), 2),
            "distraction_transitions": float(len(streaks_min)),
        }
