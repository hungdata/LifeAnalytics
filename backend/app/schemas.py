"""Pydantic v2 Schemas for LifeAnalytics RescueTime Live Heartbeat, FocusTime & Analytics API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class LiveHeartbeatRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    source: str = Field(default="desktop_agent", max_length=40)
    os_platform: str = Field(default="", max_length=32)
    app_name: str = Field(default="", max_length=120)
    app_category: str = Field(default="", max_length=120)
    domain: str = Field(default="", max_length=180)
    window_title: str = Field(default="", max_length=300)
    url: str = Field(default="", max_length=1024)
    idle_seconds: float = Field(default=0.0, ge=0.0)
    is_audible: bool = False
    ax_trusted: bool | None = None
    uia_available: bool | None = None
    automation_status: str | None = Field(default=None, max_length=40)
    timestamp: datetime | None = None


class MacOSPermissionTriggerRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    open_settings_immediately: bool = True


class DesktopPermissionTriggerRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    os_platform: str = Field(default="auto", max_length=32)
    open_settings_immediately: bool = True
    target_pane: str = Field(default="", max_length=64)


class RefreshLiveSuggestionRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    goal_hours: float = Field(default=4.0, gt=0.0, le=16.0)


class FocusTimeStartRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    target_minutes: int = Field(default=30, ge=1, le=240)
    block_level: int = Field(default=1, ge=1, le=2)
    blocked_domains: list[str] | None = None
    intervention_mode: Literal["hard", "jitai"] = "hard"


class FocusTimeStopRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)


class FocusTimeExceptionRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    domain: str = Field(..., min_length=1, max_length=180)
    reason: str = Field(..., min_length=1, max_length=200)


class FocusTimeRecordBlockRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    blocked_target: str = Field(default="facebook.com", max_length=512)


class FocusTimeBlocklistAddRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    target_app_or_domain: str = Field(..., min_length=1, max_length=512)


class FocusTimeBlocklistRemoveRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    target_app_or_domain: str = Field(..., min_length=1, max_length=512)


class FocusTimeSnoozeRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    target: str = Field(..., min_length=1, max_length=512)
    duration_sec: int = Field(default=120, ge=15, le=600)


class RuleOverrideRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    pattern: str = Field(..., min_length=1, max_length=512)
    productivity_level: int = Field(..., ge=-2, le=2)
    category: str = Field(default="Productivity", max_length=50)


class RuleOverrideRemoveRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    pattern: str = Field(..., min_length=1, max_length=512)


class YouTubeClassifyRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    url: str = Field(..., min_length=1, max_length=1024)
    window_title: str = Field(default="", max_length=300)
    prefer_ai: bool = True


class WebEventItem(BaseModel):
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    user_id: str = Field(default="local_user", max_length=64)
    source: str = Field(default="web_focus_room", max_length=40)
    app_name: str = Field(default="Browser", max_length=120)
    domain: str = Field(default="", max_length=180)
    title: str = Field(..., min_length=1, max_length=255)
    category: str = Field(default="Education", max_length=50)
    productivity_level: int | None = Field(default=None, ge=-2, le=2)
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
    user_id: str = "local_user"
    pattern_text: str = Field(..., min_length=1, max_length=255)
    predicted_category: str = "Other"
    corrected_category: str = Field(..., min_length=1, max_length=50)
    productivity_level: int = Field(default=1, ge=-2, le=2)


class UserGoalRequest(BaseModel):
    user_id: str = "local_user"
    title: str = Field(..., min_length=1, max_length=200)
    target_study_hours: float = Field(default=4.0, gt=0.0, le=16.0)
    is_completed: bool = False


class AIInsightsRequest(BaseModel):
    user_id: str = "local_user"
    study_hours: float = Field(default=0.0, ge=0.0)
    study_goal_hours: float = Field(default=4.0, gt=0.0)
    productivity_pulse: float = Field(default=0.0, ge=0.0, le=100.0)
    social_media_hours: float = Field(default=0.0, ge=0.0)
    avg_session_min: float = Field(default=45.0, ge=0.0)
    tab_switches: int = Field(default=0, ge=0)
    peak_window: str = "Chưa xác định"
    sessions: list[dict[str, Any]] = Field(default_factory=list)


class EraseUserDataRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    confirm_erasure: bool = True


class AuthSessionExchangeRequest(BaseModel):
    provider: str = Field(default="google", max_length=32)
    subject: str = Field(..., min_length=1, max_length=256)
    email: str = Field(default="", max_length=256)
    display_name: str = Field(default="", max_length=160)
    avatar_url: str = Field(default="", max_length=1024)
    timezone: str = Field(default="Asia/Ho_Chi_Minh", max_length=64)


class DeviceTokenCreateRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    device_name: str = Field(default="LifeAnalytics macOS / Browser", min_length=1, max_length=100)


class PairSessionInitRequest(BaseModel):
    pair_code: str = Field(..., min_length=6, max_length=64)
    claim_challenge: str = Field(..., min_length=64, max_length=64)
    device_name: str = Field(default="LifeAnalytics macOS", min_length=1, max_length=100)


class PairSessionApproveRequest(BaseModel):
    user_id: str = Field(default="local_user", max_length=64)
    pair_code: str = Field(..., min_length=6, max_length=64)
    claim_challenge: str = Field(default="", max_length=64)
    device_name: str = Field(default="", max_length=100)


class PairSessionClaimRequest(BaseModel):
    pair_code: str = Field(..., min_length=6, max_length=64)
    claim_verifier: str = Field(..., min_length=16, max_length=256)
