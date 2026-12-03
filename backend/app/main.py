"""
FastAPI Service for LifeAnalytics (100% Pure Web + OpenAI API Edition).

Endpoints:
- `GET  /health`
- `POST /api/v1/events/ingest` (idempotent Web session / GitHub / CSV batch ingestion)
- `POST /api/v1/feedback`
- `POST /api/v1/goals` & `GET /api/v1/goals`
- `GET  /api/v1/analytics/daily`
- `POST /api/v1/ai/insights` (server-side `OPENAI_API_KEY` or `X-OpenAI-Api-Key` header)
- `GET  /api/v1/privacy/export`
- `POST /api/v1/privacy/erase-user-data`
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Query

from backend.app.privacy import is_excluded_web_source, sanitize_text, sanitize_url
from backend.app.schemas import (
    AIInsightsRequest,
    BatchEventIngestRequest,
    BatchEventIngestResponse,
    EraseUserDataRequest,
    FeedbackRequest,
    UserGoalRequest,
)
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.scoring.focus_score import calculate_focus_score

app = FastAPI(
    title="LifeAnalytics Pure-Web & OpenAI API",
    version="2.0.0",
    description="Zero-Install Web Behavioral Analytics & OpenAI Study Coach Backend",
)


class InMemoryWebRepository:
    """Clean pluggable repository (used when Cloud PostgreSQL DSN is not attached in tests/MVP)."""

    def __init__(self) -> None:
        self.events_by_key: dict[str, dict[str, Any]] = {}
        self.feedback: list[dict[str, Any]] = []
        self.goals: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.events_by_key.clear()
        self.feedback.clear()
        self.goals.clear()


repo = InMemoryWebRepository()


@app.get("/health")
def health_check() -> dict[str, Any]:
    return {
        "status": "ok",
        "edition": "pure-web-openai-v2",
        "openai_server_key_configured": bool(os.getenv("OPENAI_API_KEY", "").strip()),
    }


@app.post("/api/v1/events/ingest", response_model=BatchEventIngestResponse)
def ingest_web_events(batch: BatchEventIngestRequest) -> BatchEventIngestResponse:
    accepted = 0
    duplicates = 0
    excluded = 0

    for item in batch.events:
        if is_excluded_web_source(item.title, item.url):
            excluded += 1
            continue
        if item.idempotency_key in repo.events_by_key:
            duplicates += 1
            continue

        repo.events_by_key[item.idempotency_key] = {
            "idempotency_key": item.idempotency_key,
            "user_id": item.user_id,
            "source": item.source,
            "title": sanitize_text(item.title),
            "category": item.category,
            "url": sanitize_url(item.url),
            "start_time": item.start_time.isoformat(),
            "end_time": item.end_time.isoformat(),
            "duration_sec": item.duration_sec,
            "hidden_duration_sec": item.hidden_duration_sec,
            "tab_switches": item.tab_switches,
            "is_passive_reading": item.is_passive_reading,
        }
        accepted += 1

    return BatchEventIngestResponse(
        accepted=accepted,
        duplicates_skipped=duplicates,
        excluded_privacy_skipped=excluded,
    )


@app.post("/api/v1/feedback")
def submit_classification_feedback(payload: FeedbackRequest) -> dict[str, Any]:
    entry = {
        "user_id": payload.user_id,
        "pattern_text": sanitize_text(payload.pattern_text),
        "predicted_category": payload.predicted_category,
        "corrected_category": payload.corrected_category,
    }
    repo.feedback.append(entry)
    return {"status": "recorded", "feedback_count": len(repo.feedback)}


@app.post("/api/v1/goals")
def upsert_user_goal(payload: UserGoalRequest) -> dict[str, Any]:
    goal = {
        "user_id": payload.user_id,
        "title": sanitize_text(payload.title),
        "target_study_hours": payload.target_study_hours,
        "is_completed": payload.is_completed,
    }
    repo.goals.append(goal)
    return {"status": "saved", "goal": goal}


@app.get("/api/v1/goals")
def list_user_goals(user_id: str = Query(default="anonymous_web_user")) -> dict[str, Any]:
    user_goals = [g for g in repo.goals if g["user_id"] == user_id]
    return {"user_id": user_id, "goals": user_goals}


@app.get("/api/v1/analytics/daily")
def get_daily_analytics(
    user_id: str = Query(default="anonymous_web_user"),
    target_date: str | None = Query(default=None, alias="date"),
) -> dict[str, Any]:
    day_str = target_date or date.today().isoformat()
    user_events = [
        ev
        for ev in repo.events_by_key.values()
        if ev["user_id"] == user_id and ev["start_time"].startswith(day_str)
    ]
    total_active_sec = sum(float(e["duration_sec"]) for e in user_events)
    study_sec = sum(
        float(e["duration_sec"])
        for e in user_events
        if e["category"] in ("Coding", "Education", "Productivity")
    )
    social_sec = sum(
        float(e["duration_sec"]) for e in user_events if e["category"] == "Social Media"
    )
    tab_switches = sum(int(e["tab_switches"]) for e in user_events)
    study_hours = study_sec / 3600.0
    avg_sess_min = (study_sec / 60.0 / len(user_events)) if user_events else 0.0

    score = calculate_focus_score(
        study_hours=study_hours,
        study_goal_hours=4.0,
        avg_session_min=avg_sess_min,
        social_media_hours=social_sec / 3600.0,
        tab_switches=tab_switches,
    )
    return {
        "user_id": user_id,
        "date": day_str,
        "event_count": len(user_events),
        "total_active_sec": round(total_active_sec, 2),
        "study_hours": round(study_hours, 2),
        "tab_switches": tab_switches,
        "focus_score": score.total_score,
        "focus_band": score.band_label,
    }


@app.post("/api/v1/ai/insights")
def create_ai_study_insights(
    req: AIInsightsRequest,
    x_openai_api_key: str | None = Header(default=None),
) -> dict[str, Any]:
    """Generate personalized Vietnamese study coaching via server or header OpenAI key."""
    score = calculate_focus_score(
        study_hours=req.study_hours,
        study_goal_hours=req.study_goal_hours,
        avg_session_min=req.avg_session_min,
        social_media_hours=req.social_media_hours,
        tab_switches=req.tab_switches,
    )
    effective_key = (x_openai_api_key or os.getenv("OPENAI_API_KEY", "")).strip()
    insight = generate_non_causal_insights(
        metrics_summary={
            "study_hours": req.study_hours,
            "study_goal_hours": req.study_goal_hours,
            "tab_switches": req.tab_switches,
            "peak_window": req.peak_window,
        },
        focus_breakdown=score.to_dict(),
        sessions=req.sessions,
        api_key=effective_key,
    )
    return {
        "focus_score": score.to_dict(),
        "insight": insight,
    }


@app.get("/api/v1/privacy/export")
def export_user_data(user_id: str = Query(...)) -> dict[str, Any]:
    events = [e for e in repo.events_by_key.values() if e["user_id"] == user_id]
    goals = [g for g in repo.goals if g["user_id"] == user_id]
    feedback = [f for f in repo.feedback if f["user_id"] == user_id]
    return {"user_id": user_id, "events": events, "goals": goals, "feedback": feedback}


@app.post("/api/v1/privacy/erase-user-data")
def erase_user_data(req: EraseUserDataRequest) -> dict[str, Any]:
    if not req.confirm_erasure:
        raise HTTPException(status_code=400, detail="confirm_erasure must be True")
    keys_to_remove = [k for k, v in repo.events_by_key.items() if v["user_id"] == req.user_id]
    for k in keys_to_remove:
        del repo.events_by_key[k]
    repo.goals = [g for g in repo.goals if g["user_id"] != req.user_id]
    repo.feedback = [f for f in repo.feedback if f["user_id"] != req.user_id]
    return {"status": "erased", "user_id": req.user_id, "deleted_events": len(keys_to_remove)}
