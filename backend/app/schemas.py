"""Pydantic v2 Request & Response Schemas for LifeAnalytics Pure-Web Backend."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class WebEventItem(BaseModel):
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    user_id: str = Field(default="anonymous_web_user", max_length=64)
    source: str = Field(default="web_focus_room", max_length=40)
    title: str = Field(..., min_length=1, max_length=255)
    category: str = Field(default="Education", max_length=50)
    url: str = Field(default="", max_length=1024)
    start_time: datetime
    end_time: datetime
    duration_sec: float = Field(..., ge=0.0, le=86400.0)
    hidden_duration_sec: float = Field(default=0.0, ge=0.0, le=86400.0)
    tab_switches: int = Field(default=0, ge=0)
    is_passive_reading: bool = False

    @model_validator(mode="after")
    def check_time_order(self) -> WebEventItem:
        if self.end_time < self.start_time:
            raise ValueError("end_time must be >= start_time")
        return self


class BatchEventIngestRequest(BaseModel):
    events: list[WebEventItem] = Field(..., min_length=1, max_length=500)


class BatchEventIngestResponse(BaseModel):
    accepted: int
    duplicates_skipped: int
    excluded_privacy_skipped: int


class FeedbackRequest(BaseModel):
    user_id: str = "anonymous_web_user"
    pattern_text: str = Field(..., min_length=1, max_length=255)
    predicted_category: str = "Other"
    corrected_category: str = Field(..., min_length=1, max_length=50)


class UserGoalRequest(BaseModel):
    user_id: str = "anonymous_web_user"
    title: str = Field(..., min_length=1, max_length=200)
    target_study_hours: float = Field(default=4.0, gt=0.0, le=16.0)
    is_completed: bool = False


class AIInsightsRequest(BaseModel):
    user_id: str = "anonymous_web_user"
    study_hours: float = Field(default=0.0, ge=0.0)
    study_goal_hours: float = Field(default=4.0, gt=0.0)
    social_media_hours: float = Field(default=0.0, ge=0.0)
    avg_session_min: float = Field(default=45.0, ge=0.0)
    tab_switches: int = Field(default=0, ge=0)
    peak_window: str = "Chưa xác định"
    sessions: list[dict[str, Any]] = Field(default_factory=list)


class EraseUserDataRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    confirm_erasure: bool = True
