"""Evidence-grounded Non-Causal Insight Generator backed by `OpenAIStudyCoach`."""

from __future__ import annotations

from typing import Any

from ml_engine.openai_service import OpenAIStudyCoach


def generate_non_causal_insights(
    metrics_summary: dict[str, Any],
    focus_breakdown: dict[str, Any],
    sessions: list[dict[str, Any]] | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Build non-causal Vietnamese study insights via OpenAI (`gpt-4o-mini`) or statistical fallback."""
    coach = OpenAIStudyCoach(api_key=api_key, model=model)
    result = coach.generate_study_insights(
        metrics_summary=metrics_summary,
        focus_breakdown=focus_breakdown,
        sessions=sessions,
    )
    if "Correlation" not in result["insight_markdown"] and "nhân quả" not in result["insight_markdown"].lower():
        result["insight_markdown"] += (
            "\n\n*(Lưu ý khoa học: Thống kê phản ánh mối tương quan quan sát được — Correlation ≠ Causation.)*"
        )
    result["used_remote_call"] = bool(coach.last_used_remote_call)
    return result
