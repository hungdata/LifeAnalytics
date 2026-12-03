"""Pydantic v2 request and response contracts for LifeAnalytics Backend API."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

PlatformType = Literal[
    "macos", "windows", "linux", "android", "ios", "browser", "vscode"
]

CollectorType = Literal[
    "activitywatch",
    "android_usagestats",
    "browser_extension",
    "vscode_extension",
    "calendar_sync",
    "health_connect",
    "manual",
]

CategorySlug = Literal[
    "education",
    "coding",
    "productivity",
    "personal",
    "entertainment",
    "social_media",
    "other",
]

CategoryDisplayName = Literal[
    "Education",
    "Coding",
    "Productivity",
    "Personal",
    "Entertainment",
    "Social Media",
    "Other",
]

FocusBand = Literal["Xuất sắc", "Khá tốt", "Trung bình", "Cần cải thiện"]

GoalType = Literal[
    "min_daily_hours",
    "max_daily_hours",
    "min_focus_sessions",
    "target_focus_score",
    "weekly_study_hours",
]

GoalUnit = Literal["hours", "minutes", "sessions", "score"]

CATEGORY_NORMALIZATION_MAP: dict[str, CategorySlug] = {
    "education": "education",
    "coding": "coding",
    "productivity": "productivity",
    "personal": "personal",
    "entertainment": "entertainment",
    "social_media": "social_media",
    "social media": "social_media",
    "other": "other",
}


def normalize_category_slug(value: str) -> CategorySlug:
    """Normalize a category display name or slug into a canonical slug."""
    cleaned = value.strip().lower().replace("-", "_")
    if cleaned not in CATEGORY_NORMALIZATION_MAP:
        allowed = ", ".join(sorted(set(CATEGORY_NORMALIZATION_MAP.values())))
        raise ValueError(f"Unsupported category '{value}'. Allowed: {allowed}")
    return CATEGORY_NORMALIZATION_MAP[cleaned]


def _ensure_utc_datetime(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class HealthResponse(BaseModel):
    """Health and capability status of the FastAPI ingestion & serving layer."""

    status: Literal["ok"] = "ok"
    service: str = "lifeanalytics-backend"
    version: str = "1.0.0"
    local_first_privacy: bool = True
    storage_backend: str
    categories_loaded: int
    timestamp: datetime


class DeviceRegisterRequest(BaseModel):
    """Register or refresh a collector device belonging to a user."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    device_fingerprint_hash: str = Field(..., min_length=8, max_length=128)
    device_name: str = Field(..., min_length=1, max_length=100)
    platform: PlatformType
    collector_type: CollectorType
    collector_version: str | None = Field(default=None, max_length=32)
    os_version: str | None = Field(default=None, max_length=64)


class DeviceRegisterResponse(BaseModel):
    """Registered collector device metadata."""

    device_id: UUID
    user_id: UUID
    device_name: str
    platform: PlatformType
    collector_type: CollectorType
    is_active: bool = True
    created_at: datetime


class RawEventItem(BaseModel):
    """Single activity event item in an idempotent client sync batch."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    idempotency_key: str = Field(
        ...,
        min_length=8,
        max_length=128,
        validation_alias=AliasChoices("idempotency_key", "event_uid"),
    )
    source: str = Field(..., min_length=1, max_length=64)
    start_time: datetime = Field(
        ..., validation_alias=AliasChoices("start_time", "start_ts")
    )
    end_time: datetime = Field(
        ..., validation_alias=AliasChoices("end_time", "end_ts")
    )
    duration_sec: float | None = Field(default=None, ge=0.0)
    app_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        validation_alias=AliasChoices("app_name", "app"),
    )
    window_title: str | None = Field(
        default=None,
        max_length=2000,
        validation_alias=AliasChoices("window_title", "title"),
    )
    url: str | None = Field(default=None, max_length=2048)
    is_afk: bool = False
    category: str | None = None
    payload_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("start_time", "end_time", mode="after")
    @classmethod
    def validate_tz(cls, value: datetime) -> datetime:
        return _ensure_utc_datetime(value)

    @field_validator("category", mode="after")
    @classmethod
    def validate_optional_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_category_slug(value)

    @model_validator(mode="after")
    def validate_temporal_bounds(self) -> RawEventItem:
        if self.end_time < self.start_time:
            raise ValueError("end_time must be greater than or equal to start_time")
        computed_sec = (self.end_time - self.start_time).total_seconds()
        if self.duration_sec is None:
            self.duration_sec = round(computed_sec, 3)
        elif self.duration_sec < 0:
            raise ValueError("duration_sec must be non-negative")
        return self


class BatchEventIngestRequest(BaseModel):
    """Batch ingestion payload supporting offline-first desktop and mobile collectors."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    device_id: UUID
    platform: PlatformType = "macos"
    excluded_apps: list[str] = Field(default_factory=list)
    events: list[RawEventItem] = Field(..., min_length=1, max_length=1000)


class IngestedEventSummary(BaseModel):
    """Per-event ingestion result with privacy sanitization outcome."""

    idempotency_key: str
    status: Literal["inserted", "duplicate_ignored", "excluded_sensitive_app"]
    category_slug: CategorySlug | None = None
    sanitized_title: str | None = None
    sanitized_url: str | None = None
    domain: str | None = None
    redactions_applied: list[str] = Field(default_factory=list)


class BatchEventIngestResponse(BaseModel):
    """Summary response for idempotent batch event ingestion."""

    user_id: UUID
    device_id: UUID
    received_count: int = Field(..., ge=0)
    inserted_count: int = Field(..., ge=0)
    duplicate_count: int = Field(..., ge=0)
    excluded_count: int = Field(..., ge=0)
    server_received_at: datetime
    results: list[IngestedEventSummary]


class ClassificationFeedbackRequest(BaseModel):
    """Human-in-the-loop override for activity classification retraining."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    activity_event_id: int | None = Field(default=None, ge=1)
    app_name: str = Field(..., min_length=1, max_length=255)
    domain: str | None = Field(default=None, max_length=255)
    title_pattern: str | None = Field(default=None, max_length=500)
    previous_category: str | None = None
    corrected_category: str
    apply_as_permanent_rule: bool = False

    @field_validator("previous_category", mode="after")
    @classmethod
    def validate_prev_cat(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_category_slug(value)

    @field_validator("corrected_category", mode="after")
    @classmethod
    def validate_corr_cat(cls, value: str) -> str:
        return normalize_category_slug(value)


class ClassificationFeedbackResponse(BaseModel):
    """Recorded classification feedback acknowledgement."""

    feedback_id: int
    user_id: UUID
    idempotency_key: str
    app_name: str
    sanitized_title_pattern: str | None = None
    previous_category: CategorySlug | None = None
    corrected_category: CategorySlug
    apply_as_permanent_rule: bool
    status: Literal["recorded", "duplicate_ignored"]
    created_at: datetime


class UserGoalCreateRequest(BaseModel):
    """Create or update a measurable personal goal."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    category: str | None = None
    goal_type: GoalType
    title: str = Field(..., min_length=1, max_length=200)
    target_value: float = Field(..., gt=0.0)
    unit: GoalUnit = "hours"
    start_date: date
    end_date: date | None = None
    is_active: bool = True

    @field_validator("category", mode="after")
    @classmethod
    def validate_goal_cat(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_category_slug(value)

    @model_validator(mode="after")
    def validate_goal_dates(self) -> UserGoalCreateRequest:
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date")
        return self


class UserGoalResponse(BaseModel):
    """Persisted personal goal entity."""

    goal_id: UUID
    user_id: UUID
    category: CategorySlug | None = None
    goal_type: GoalType
    title: str
    target_value: float
    unit: GoalUnit
    start_date: date
    end_date: date | None = None
    is_active: bool
    created_at: datetime


class FocusScoreBreakdown(BaseModel):
    """4-pillar weighted Focus Score (0-100) breakdown."""

    study_goal_ratio_component: float = Field(..., ge=0.0, le=35.0)
    deep_focus_continuity_component: float = Field(..., ge=0.0, le=30.0)
    low_switching_penalty_component: float = Field(..., ge=0.0, le=20.0)
    daily_goal_completion_component: float = Field(..., ge=0.0, le=15.0)
    total_focus_score: float = Field(..., ge=0.0, le=100.0)
    focus_band: FocusBand


class DailyMetricsResponse(BaseModel):
    """Gold-layer daily behavioral metrics and Focus Score for a single date."""

    user_id: UUID
    metric_date: date
    timezone: str = "Asia/Ho_Chi_Minh"
    total_active_sec: float = Field(..., ge=0.0, le=86400.0)
    category_durations_sec: dict[CategorySlug, float]
    desktop_active_sec: float = Field(default=0.0, ge=0.0)
    mobile_active_sec: float = Field(default=0.0, ge=0.0)
    multitasking_overlap_sec: float = Field(default=0.0, ge=0.0)
    focus_session_count: int = Field(default=0, ge=0)
    avg_focus_session_sec: float = Field(default=0.0, ge=0.0)
    context_switch_count: int = Field(default=0, ge=0)
    peak_study_hour: int | None = Field(default=None, ge=0, le=23)
    focus_score: float = Field(..., ge=0.0, le=100.0)
    focus_band: FocusBand
    focus_breakdown: FocusScoreBreakdown
    event_count: int = Field(default=0, ge=0)


class WeeklyMetricsResponse(BaseModel):
    """Gold-layer weekly rollup metrics across an ISO week."""

    user_id: UUID
    week_start_date: date
    week_end_date: date
    total_active_sec: float = Field(..., ge=0.0)
    productive_sec: float = Field(..., ge=0.0)
    distraction_sec: float = Field(..., ge=0.0)
    avg_daily_focus_score: float = Field(..., ge=0.0, le=100.0)
    study_trend_slope: float | None = None
    goals_met_days: int = Field(default=0, ge=0, le=7)
    top_productive_apps: list[str] = Field(default_factory=list)
    top_distraction_apps: list[str] = Field(default_factory=list)


class PrivacyExportResponse(BaseModel):
    """Portable JSON export of all user-owned records (GDPR Art. 20 / Play Store)."""

    user_id: UUID
    exported_at: datetime
    schema_version: str = "1.0.0"
    privacy_guarantee: str = (
        "Sanitized metadata only. Zero keystrokes, screenshots, passwords, or raw tokens stored."
    )
    devices: list[dict[str, Any]]
    events: list[dict[str, Any]]
    feedback: list[dict[str, Any]]
    goals: list[dict[str, Any]]


class PrivacyEraseRequest(BaseModel):
    """Explicit right-to-erasure request (GDPR Art. 17 & Google Play Data Safety)."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    confirmation_phrase: Literal["ERASE_ALL_MY_DATA"]
    reason: str | None = Field(default=None, max_length=500)


class PrivacyEraseResponse(BaseModel):
    """Cryptographic/cascading deletion receipt for user data erasure."""

    user_id: UUID
    erased_at: datetime
    erasure_receipt_id: UUID
    purged_counts: dict[str, int]
    compliance_standard: str = "GDPR-Art17_GooglePlay-DataSafety"
    status: Literal["erased"] = "erased"
