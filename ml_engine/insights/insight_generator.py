"""Evidence-Grounded Natural Language Insight Builder & Non-Causality Guardrails.

Generates human-readable Vietnamese analytical insights strictly backed by verified
statistical metrics (sample size N, Spearman rho, p-value, Mann-Whitney medians,
OLS trend slopes, and 7x24 heatmap windows). Enforces mandatory non-causal framing:
`Correlation != Causation`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ml_engine.analytics.behavioral_clustering import BehavioralStatsAnalyzer

MANDATORY_NON_CAUSAL_DISCLAIMER_VI: str = (
    "Lưu ý khoa học dữ liệu: Mối tương quan thống kê không đồng nghĩa với quan hệ nhân quả "
    "(Correlation != Causation). Nhận định chỉ phản ánh xu hướng quan sát trên dữ liệu cá nhân."
)

FORBIDDEN_CAUSAL_PATTERNS = re.compile(
    r"(\bgây\s+ra\b|\blà\s+nguyên\s+nhân\s+trực\s+tiếp\b|\bchứng\s+minh\s+chắc\s+chắn\b|"
    r"\bdirectly\s+causes\b|\bproves\s+that\b|\bis\s+the\s+sole\s+cause\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class InsightCard:
    """Structured analytical insight aligned with PostgreSQL `insights` table."""

    insight_type: str
    title: str
    body_vi: str
    evidence_metrics: Dict[str, Any] = field(default_factory=dict)
    sample_size_days: int = 0
    is_statistically_significant: bool = False
    disclaimer_vi: str = MANDATORY_NON_CAUSAL_DISCLAIMER_VI

    def to_dict(self) -> Dict[str, Any]:
        return {
            "insight_type": self.insight_type,
            "title": self.title,
            "body_vi": self.body_vi,
            "evidence_metrics": dict(self.evidence_metrics),
            "sample_size_days": self.sample_size_days,
            "is_statistically_significant": self.is_statistically_significant,
            "disclaimer_vi": self.disclaimer_vi,
        }


class InsightGenerator:
    """Deterministic statistical insight builder + privacy-safe LLM narration prompt builder."""

    def __init__(self, min_days_for_correlation: int = 7) -> None:
        self.min_days_for_correlation = max(3, int(min_days_for_correlation))

    def generate_from_summaries(
        self,
        daily_summaries: Sequence[Dict[str, Any]],
        heatmap_summary: Optional[Dict[str, Any]] = None,
    ) -> List[InsightCard]:
        """Produce verified `InsightCard` list from daily metric records and optional heatmap."""
        n_days = len(daily_summaries)
        cards: List[InsightCard] = []

        if n_days < 3:
            cards.append(
                InsightCard(
                    insight_type="insufficient_data",
                    title="Đang tích lũy dữ liệu nền (Cold-Start)",
                    body_vi=(
                        f"Hiện mới ghi nhận {n_days} ngày dữ liệu. Hệ thống cần tối thiểu "
                        f"{self.min_days_for_correlation} ngày để kiểm định tương quan thống kê "
                        "đáng tin cậy."
                    ),
                    evidence_metrics={"observed_days": n_days, "required_days": self.min_days_for_correlation},
                    sample_size_days=n_days,
                    is_statistically_significant=False,
                )
            )
            return cards

        # 1. Peak 2-Hour Study Window Insight (if heatmap available with non-zero study activity)
        if heatmap_summary and float(heatmap_summary.get("peak_2h_total_minutes", 0.0)) > 0.0:
            win = str(heatmap_summary["peak_2h_window"])
            win_min = float(heatmap_summary["peak_2h_total_minutes"])
            cards.append(
                InsightCard(
                    insight_type="peak_window",
                    title=f"Khung giờ vàng tập trung: {win}",
                    body_vi=(
                        f"Trên {n_days} ngày quan sát, khung giờ {win} ghi nhận tổng thời lượng "
                        f"học tập & lập trình cao nhất ({win_min:.0f} phút tích lũy). Bạn có thể "
                        "ưu tiên xếp các tác vụ đòi hỏi tư duy sâu vào khung giờ này."
                    ),
                    evidence_metrics={
                        "peak_2h_window": win,
                        "peak_2h_total_minutes": round(win_min, 2),
                    },
                    sample_size_days=n_days,
                    is_statistically_significant=True,
                )
            )

        study_series = np.asarray(
            [
                float(d.get("study_minutes", 0.0)) + float(d.get("coding_minutes", 0.0))
                if "productive_minutes" not in d
                else float(d["productive_minutes"])
                for d in daily_summaries
            ],
            dtype=np.float64,
        )
        social_series = np.asarray(
            [float(d.get("social_media_minutes", 0.0)) for d in daily_summaries],
            dtype=np.float64,
        )

        # 2. Social Media vs. Study Time Non-Causal Correlation Insight
        if n_days >= self.min_days_for_correlation:
            corr = BehavioralStatsAnalyzer.spearman_correlation(
                social_series.tolist(), study_series.tolist()
            )
            rho = float(corr["rho"])
            pval = float(corr["p_value"])
            sig = bool(corr["significant_at_005"])

            median_social = float(np.median(social_series))
            high_social_study = study_series[social_series > median_social]
            low_social_study = study_series[social_series <= median_social]
            med_high = float(np.median(high_social_study)) if len(high_social_study) else 0.0
            med_low = float(np.median(low_social_study)) if len(low_social_study) else 0.0

            if sig and abs(rho) >= 0.30:
                direction_str = "nghịch biến" if rho < 0 else "đồng biến"
                body = (
                    f"Qua {n_days} ngày quan sát, thời lượng mạng xã hội và thời lượng học tập "
                    f"có mối liên hệ {direction_str} có ý nghĩa thống kê (Spearman rho = {rho:.2f}, "
                    f"p = {pval:.4f}). Những ngày dùng mạng xã hội trên mức trung vị "
                    f"({median_social:.0f} phút) ghi nhận trung vị {med_high:.0f} phút học tập, "
                    f"so với {med_low:.0f} phút ở nhóm ngày còn lại."
                )
            else:
                body = (
                    f"Qua {n_days} ngày quan sát, dữ liệu chưa ghi nhận mối tương quan tuyến tính/hạng "
                    f"đủ mạnh giữa thời lượng mạng xã hội và thời lượng học tập "
                    f"(Spearman rho = {rho:.2f}, p = {pval:.4f} >= 0.05)."
                )

            cards.append(
                InsightCard(
                    insight_type="social_study_correlation",
                    title="Phân tích liên hệ Mạng xã hội & Thời lượng học tập",
                    body_vi=body,
                    evidence_metrics={
                        "spearman_rho": rho,
                        "p_value": pval,
                        "median_social_minutes": round(median_social, 1),
                        "median_study_when_high_social": round(med_high, 1),
                        "median_study_when_low_social": round(med_low, 1),
                    },
                    sample_size_days=n_days,
                    is_statistically_significant=sig,
                )
            )

        # 3. Linear Study Trajectory Insight
        trend = BehavioralStatsAnalyzer.compute_linear_trend_slope(study_series.tolist())
        slope = float(trend["slope_per_day"])
        mean_study = float(np.mean(study_series))
        if abs(slope) >= 1.5:
            trend_word = "tăng trung bình" if slope > 0 else "giảm trung bình"
            cards.append(
                InsightCard(
                    insight_type="trend_trajectory",
                    title="Xu hướng nhịp độ học tập theo thời gian",
                    body_vi=(
                        f"Trong chuỗi {n_days} ngày gần nhất (trung bình {mean_study:.0f} phút/ngày), "
                        f"thời lượng tập trung đang có xu hướng {trend_word} "
                        f"{abs(slope):.1f} phút mỗi ngày."
                    ),
                    evidence_metrics={
                        "slope_minutes_per_day": slope,
                        "mean_study_minutes": round(mean_study, 1),
                    },
                    sample_size_days=n_days,
                    is_statistically_significant=abs(slope) >= 3.0,
                )
            )

        # 4. Cross-device Multitasking Overlap Insight
        overlap_series = np.asarray(
            [float(d.get("multitasking_overlap_minutes", 0.0)) for d in daily_summaries],
            dtype=np.float64,
        )
        mean_overlap = float(np.mean(overlap_series))
        if mean_overlap >= 5.0:
            cards.append(
                InsightCard(
                    insight_type="multitasking_overlap",
                    title="Phát hiện phân mảnh chú ý đa thiết bị (Cross-Device Overlap)",
                    body_vi=(
                        f"Trung bình mỗi ngày có {mean_overlap:.1f} phút sử dụng điện thoại "
                        "xen kẽ ngay trong lúc phiên học tập trên máy tính đang mở. "
                        "Đặt điện thoại ngoài tầm tay trong phiên Deep Work có thể giúp bảo toàn mạch tập trung."
                    ),
                    evidence_metrics={"mean_overlap_minutes": round(mean_overlap, 2)},
                    sample_size_days=n_days,
                    is_statistically_significant=mean_overlap >= 10.0,
                )
            )

        return cards

    @staticmethod
    def build_llm_narration_prompt(
        aggregated_evidence: Dict[str, Any],
    ) -> Dict[str, str]:
        """Construct a privacy-preserving, hallucination-guarded LLM prompt from summary stats."""
        safe_json = json.dumps(aggregated_evidence, ensure_ascii=False, indent=2)
        system_prompt = (
            "Bạn là Chuyên gia Phân tích Hành vi Dữ liệu Cá nhân của nền tảng LifeAnalytics. "
            "NHIỆM VỤ BẮT BUỘC:\n"
            "1. Chỉ diễn giải đúng các con số có mặt trong JSON bằng chứng thống kê được cung cấp; "
            "tuyệt đối KHÔNG tự bịa số liệu hay giả định thông tin ngoài dữ liệu.\n"
            "2. TUYỆT ĐỐI KHÔNG khẳng định quan hệ nhân quả (cấm dùng các cụm từ 'gây ra', "
            "'là nguyên nhân trực tiếp', 'directly causes', 'proves that'). Chỉ sử dụng ngôn ngữ "
            "mô tả tương quan quan sát ('có xu hướng đi kèm', 'ghi nhận tương quan').\n"
            f"3. Luôn kết thúc bằng tuyên bố miễn trừ: \"{MANDATORY_NON_CAUSAL_DISCLAIMER_VI}\""
        )
        user_prompt = (
            "Hãy tóm tắt ngắn gọn (3-4 câu tiếng Việt rõ ràng, khách quan) các chỉ số hành vi "
            f"đã kiểm chứng dưới đây:\n```json\n{safe_json}\n```"
        )
        return {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "mandatory_disclaimer": MANDATORY_NON_CAUSAL_DISCLAIMER_VI,
        }

    @staticmethod
    def validate_and_enforce_non_causality(narration_text: str) -> Tuple[str, bool]:
        """Verify generated text contains zero causal claims and append mandatory disclaimer."""
        has_causal_violation = bool(FORBIDDEN_CAUSAL_PATTERNS.search(narration_text))
        cleaned = narration_text.strip()
        if "Correlation != Causation" not in cleaned and "Correlation ≠ Causation" not in cleaned:
            cleaned = f"{cleaned}\n\n{MANDATORY_NON_CAUSAL_DISCLAIMER_VI}"
        return cleaned, not has_causal_violation
