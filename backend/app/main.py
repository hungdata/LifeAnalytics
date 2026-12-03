"""FastAPI Ingestion, Serving & Privacy Compliance Service for LifeAnalytics."""

from __future__ import annotations

import threading
from datetime import date, datetime, timezone
from typing import Any, Protocol
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware

from backend.app.privacy import PrivacySanitizer, sanitize_window_title
from backend.app.schemas import (
    BatchEventIngestRequest,
    BatchEventIngestResponse,
    CategorySlug,
    ClassificationFeedbackRequest,
    ClassificationFeedbackResponse,
    DailyMetricsResponse,
    DeviceRegisterRequest,
    DeviceRegisterResponse,
    FocusBand,
    FocusScoreBreakdown,
    HealthResponse,
    IngestedEventSummary,
    PrivacyEraseRequest,
    PrivacyEraseResponse,
    PrivacyExportResponse,
    UserGoalCreateRequest,
    UserGoalResponse,
)

SYSTEM_ACTIVITY_CATEGORIES: tuple[dict[str, Any], ...] = (
    {
        "category_id": 1,
        "slug": "education",
        "display_name": "Education",
        "display_name_vi": "Học tập & Nghiên cứu",
        "productivity_weight": 1.00,
        "is_productive": True,
        "is_distraction": False,
        "color_hex": "#2563EB",
    },
    {
        "category_id": 2,
        "slug": "coding",
        "display_name": "Coding",
        "display_name_vi": "Lập trình & Kỹ thuật",
        "productivity_weight": 1.00,
        "is_productive": True,
        "is_distraction": False,
        "color_hex": "#10B981",
    },
    {
        "category_id": 3,
        "slug": "productivity",
        "display_name": "Productivity",
        "display_name_vi": "Công việc & Năng suất",
        "productivity_weight": 0.85,
        "is_productive": True,
        "is_distraction": False,
        "color_hex": "#0EA5E9",
    },
    {
        "category_id": 4,
        "slug": "personal",
        "display_name": "Personal",
        "display_name_vi": "Cá nhân & Đời sống",
        "productivity_weight": 0.20,
        "is_productive": False,
        "is_distraction": False,
        "color_hex": "#8B5CF6",
    },
    {
        "category_id": 5,
        "slug": "entertainment",
        "display_name": "Entertainment",
        "display_name_vi": "Giải trí",
        "productivity_weight": -0.40,
        "is_productive": False,
        "is_distraction": True,
        "color_hex": "#F59E0B",
    },
    {
        "category_id": 6,
        "slug": "social_media",
        "display_name": "Social Media",
        "display_name_vi": "Mạng xã hội",
        "productivity_weight": -0.75,
        "is_productive": False,
        "is_distraction": True,
        "color_hex": "#EF4444",
    },
    {
        "category_id": 7,
        "slug": "other",
        "display_name": "Other",
        "display_name_vi": "Khác / Chưa phân loại",
        "productivity_weight": 0.00,
        "is_productive": False,
        "is_distraction": False,
        "color_hex": "#64748B",
    },
)

ALL_CATEGORY_SLUGS: tuple[CategorySlug, ...] = (
    "education",
    "coding",
    "productivity",
    "personal",
    "entertainment",
    "social_media",
    "other",
)

PRODUCTIVE_SLUGS: frozenset[str] = frozenset({"education", "coding", "productivity"})


def _infer_category_slug(
    app_name: str,
    sanitized_title: str | None,
    domain: str | None,
) -> CategorySlug:
    """Deterministic Tier-1 fallback classifier when client does not supply a category."""
    haystack = " ".join(
        part.lower()
        for part in (app_name, sanitized_title or "", domain or "")
        if part
    )
    if any(
        kw in haystack
        for kw in (
            "vscode",
            "visual studio code",
            "pycharm",
            "intellij",
            "cursor",
            "iterm",
            "terminal",
            "github.com",
            "gitlab.com",
            "stackoverflow.com",
            "leetcode.com",
        )
    ):
        return "coding"
    if any(
        kw in haystack
        for kw in (
            "coursera",
            "udemy",
            "edx.org",
            "arxiv.org",
            "scholar.google",
            "documentation",
            "giáo trình",
            "bài giảng",
            "anki",
            "zotero",
        )
    ):
        return "education"
    if any(
        kw in haystack
        for kw in (
            "facebook",
            "instagram",
            "tiktok",
            "threads.net",
            "twitter.com",
            "x.com",
            "reddit.com",
        )
    ):
        return "social_media"
    if any(
        kw in haystack
        for kw in ("netflix", "spotify", "twitch.tv", "steam", "valorant", "roblox")
    ):
        return "entertainment"
    if any(
        kw in haystack
        for kw in ("notion", "obsidian", "google calendar", "linear.app", "jira", "slack")
    ):
        return "productivity"
    return "other"


def _compute_focus_band(score: float) -> FocusBand:
    if score >= 80.0:
        return "Xuất sắc"
    if score >= 65.0:
        return "Khá tốt"
    if score >= 45.0:
        return "Trung bình"
    return "Cần cải thiện"


def _merge_intervals(intervals: list[tuple[datetime, datetime]]) -> float:
    """O(N log N) sweep-line union returning total non-overlapping seconds."""
    if not intervals:
        return 0.0
    sorted_iv = sorted(intervals, key=lambda pair: (pair[0], pair[1]))
    cur_start, cur_end = sorted_iv[0]
    total_sec = 0.0
    for nxt_start, nxt_end in sorted_iv[1:]:
        if nxt_start <= cur_end:
            if nxt_end > cur_end:
                cur_end = nxt_end
        else:
            total_sec += (cur_end - cur_start).total_seconds()
            cur_start, cur_end = nxt_start, nxt_end
    total_sec += (cur_end - cur_start).total_seconds()
    return max(0.0, total_sec)


def _compute_cross_platform_overlap_sec(
    desktop_intervals: list[tuple[datetime, datetime]],
    mobile_intervals: list[tuple[datetime, datetime]],
) -> float:
    """Compute exact intersection seconds between desktop union and mobile union."""
    if not desktop_intervals or not mobile_intervals:
        return 0.0
    d_total = _merge_intervals(desktop_intervals)
    m_total = _merge_intervals(mobile_intervals)
    combined = _merge_intervals(desktop_intervals + mobile_intervals)
    return max(0.0, round((d_total + m_total) - combined, 3))


class LifeAnalyticsRepository(Protocol):
    """Pluggable storage interface supporting in-memory MVP and PostgreSQL 16."""

    @property
    def backend_name(self) -> str: ...

    def list_categories(self) -> list[dict[str, Any]]: ...

    def register_device(self, req: DeviceRegisterRequest) -> DeviceRegisterResponse: ...

    def ingest_batch(
        self, req: BatchEventIngestRequest, sanitizer: PrivacySanitizer
    ) -> BatchEventIngestResponse: ...

    def record_feedback(
        self, req: ClassificationFeedbackRequest
    ) -> ClassificationFeedbackResponse: ...

    def list_feedback(self, user_id: UUID) -> list[dict[str, Any]]: ...

    def create_goal(self, req: UserGoalCreateRequest) -> UserGoalResponse: ...

    def list_goals(
        self, user_id: UUID, active_only: bool = True
    ) -> list[UserGoalResponse]: ...

    def get_daily_metrics(
        self, user_id: UUID, metric_date: date, timezone_name: str
    ) -> DailyMetricsResponse: ...

    def export_user_data(self, user_id: UUID) -> PrivacyExportResponse: ...

    def erase_user_data(self, req: PrivacyEraseRequest) -> PrivacyEraseResponse: ...


class InMemoryRepository:
    """Thread-safe, zero-mock-data repository implementing all 12 schema concepts."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._categories: list[dict[str, Any]] = [
            dict(item) for item in SYSTEM_ACTIVITY_CATEGORIES
        ]
        # All user-specific collections start strictly empty (STRICT REAL DATA ONLY)
        self._users: set[UUID] = set()
        self._devices_by_key: dict[tuple[UUID, str], dict[str, Any]] = {}
        self._events_by_idempotency: dict[str, dict[str, Any]] = {}
        self._feedback_by_idempotency: dict[str, dict[str, Any]] = {}
        self._permanent_rules: dict[tuple[UUID, str], CategorySlug] = {}
        self._goals: dict[UUID, dict[str, Any]] = {}
        self._feedback_seq: int = 0

    @property
    def backend_name(self) -> str:
        return "in_memory_oltp"

    def list_categories(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(cat) for cat in self._categories]

    def register_device(self, req: DeviceRegisterRequest) -> DeviceRegisterResponse:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._users.add(req.user_id)
            lookup_key = (req.user_id, req.device_fingerprint_hash)
            existing = self._devices_by_key.get(lookup_key)
            if existing is not None:
                existing["device_name"] = req.device_name
                existing["collector_version"] = req.collector_version
                existing["os_version"] = req.os_version
                existing["last_seen_at"] = now
                return DeviceRegisterResponse(**existing)

            record = {
                "device_id": uuid4(),
                "user_id": req.user_id,
                "device_name": req.device_name,
                "platform": req.platform,
                "collector_type": req.collector_type,
                "collector_version": req.collector_version,
                "os_version": req.os_version,
                "is_active": True,
                "created_at": now,
                "last_seen_at": now,
            }
            self._devices_by_key[lookup_key] = record
            return DeviceRegisterResponse(**record)

    def ingest_batch(
        self, req: BatchEventIngestRequest, sanitizer: PrivacySanitizer
    ) -> BatchEventIngestResponse:
        now = datetime.now(timezone.utc)
        inserted_count = 0
        duplicate_count = 0
        excluded_count = 0
        summaries: list[IngestedEventSummary] = []

        with self._lock:
            self._users.add(req.user_id)
            for item in req.events:
                sanitized = sanitizer.sanitize_event(
                    app_name=item.app_name,
                    window_title=item.window_title,
                    url=item.url,
                    extra_excluded_apps=req.excluded_apps,
                )

                if sanitized.is_excluded:
                    excluded_count += 1
                    summaries.append(
                        IngestedEventSummary(
                            idempotency_key=item.idempotency_key,
                            status="excluded_sensitive_app",
                            category_slug=None,
                            sanitized_title=None,
                            sanitized_url=None,
                            domain=None,
                            redactions_applied=sanitized.redactions_applied,
                        )
                    )
                    continue

                if item.idempotency_key in self._events_by_idempotency:
                    existing_ev = self._events_by_idempotency[item.idempotency_key]
                    duplicate_count += 1
                    summaries.append(
                        IngestedEventSummary(
                            idempotency_key=item.idempotency_key,
                            status="duplicate_ignored",
                            category_slug=existing_ev["category_slug"],
                            sanitized_title=existing_ev["sanitized_title"],
                            sanitized_url=existing_ev["sanitized_url"],
                            domain=existing_ev["domain"],
                            redactions_applied=existing_ev["redactions_applied"],
                        )
                    )
                    continue

                # Priority 0: User permanent feedback rule -> Priority 1: Explicit payload -> Tier 1 fallback
                rule_cat = self._permanent_rules.get(
                    (req.user_id, sanitized.app_name.lower())
                )
                if rule_cat is not None:
                    resolved_category: CategorySlug = rule_cat
                elif item.category is not None:
                    resolved_category = item.category  # type: ignore[assignment]
                else:
                    resolved_category = _infer_category_slug(
                        sanitized.app_name,
                        sanitized.sanitized_title,
                        sanitized.domain,
                    )

                duration_val = (
                    item.duration_sec
                    if item.duration_sec is not None
                    else (item.end_time - item.start_time).total_seconds()
                )
                stored_record = {
                    "user_id": req.user_id,
                    "device_id": req.device_id,
                    "platform": req.platform,
                    "idempotency_key": item.idempotency_key,
                    "source": item.source,
                    "start_time": item.start_time,
                    "end_time": item.end_time,
                    "duration_sec": float(duration_val),
                    "app_name": sanitized.app_name,
                    "sanitized_title": sanitized.sanitized_title,
                    "sanitized_url": sanitized.sanitized_url,
                    "domain": sanitized.domain,
                    "is_afk": item.is_afk,
                    "category_slug": resolved_category,
                    "privacy_scrubbed": True,
                    "redactions_applied": sanitized.redactions_applied,
                    "payload_metadata": dict(item.payload_metadata),
                    "ingested_at": now,
                }
                self._events_by_idempotency[item.idempotency_key] = stored_record
                inserted_count += 1
                summaries.append(
                    IngestedEventSummary(
                        idempotency_key=item.idempotency_key,
                        status="inserted",
                        category_slug=resolved_category,
                        sanitized_title=sanitized.sanitized_title,
                        sanitized_url=sanitized.sanitized_url,
                        domain=sanitized.domain,
                        redactions_applied=sanitized.redactions_applied,
                    )
                )

        return BatchEventIngestResponse(
            user_id=req.user_id,
            device_id=req.device_id,
            received_count=len(req.events),
            inserted_count=inserted_count,
            duplicate_count=duplicate_count,
            excluded_count=excluded_count,
            server_received_at=now,
            results=summaries,
        )

    def record_feedback(
        self, req: ClassificationFeedbackRequest
    ) -> ClassificationFeedbackResponse:
        now = datetime.now(timezone.utc)
        sanitized_pattern, _ = sanitize_window_title(req.title_pattern)
        with self._lock:
            self._users.add(req.user_id)
            existing = self._feedback_by_idempotency.get(req.idempotency_key)
            if existing is not None:
                return ClassificationFeedbackResponse(
                    feedback_id=existing["feedback_id"],
                    user_id=existing["user_id"],
                    idempotency_key=existing["idempotency_key"],
                    app_name=existing["app_name"],
                    sanitized_title_pattern=existing["sanitized_title_pattern"],
                    previous_category=existing["previous_category"],
                    corrected_category=existing["corrected_category"],
                    apply_as_permanent_rule=existing["apply_as_permanent_rule"],
                    status="duplicate_ignored",
                    created_at=existing["created_at"],
                )

            self._feedback_seq += 1
            corrected_slug: CategorySlug = req.corrected_category  # type: ignore[assignment]
            prev_slug: CategorySlug | None = req.previous_category  # type: ignore[assignment]
            record = {
                "feedback_id": self._feedback_seq,
                "user_id": req.user_id,
                "activity_event_id": req.activity_event_id,
                "idempotency_key": req.idempotency_key,
                "app_name": req.app_name.strip(),
                "domain": req.domain,
                "sanitized_title_pattern": sanitized_pattern,
                "previous_category": prev_slug,
                "corrected_category": corrected_slug,
                "apply_as_permanent_rule": req.apply_as_permanent_rule,
                "created_at": now,
            }
            self._feedback_by_idempotency[req.idempotency_key] = record
            if req.apply_as_permanent_rule:
                self._permanent_rules[(req.user_id, req.app_name.strip().lower())] = (
                    corrected_slug
                )

            return ClassificationFeedbackResponse(
                feedback_id=record["feedback_id"],
                user_id=req.user_id,
                idempotency_key=req.idempotency_key,
                app_name=record["app_name"],
                sanitized_title_pattern=sanitized_pattern,
                previous_category=prev_slug,
                corrected_category=corrected_slug,
                apply_as_permanent_rule=req.apply_as_permanent_rule,
                status="recorded",
                created_at=now,
            )

    def list_feedback(self, user_id: UUID) -> list[dict[str, Any]]:
        with self._lock:
            return [
                dict(fb)
                for fb in self._feedback_by_idempotency.values()
                if fb["user_id"] == user_id
            ]

    def create_goal(self, req: UserGoalCreateRequest) -> UserGoalResponse:
        now = datetime.now(timezone.utc)
        goal_id = uuid4()
        cat_slug: CategorySlug | None = req.category  # type: ignore[assignment]
        record = {
            "goal_id": goal_id,
            "user_id": req.user_id,
            "category": cat_slug,
            "goal_type": req.goal_type,
            "title": req.title,
            "target_value": req.target_value,
            "unit": req.unit,
            "start_date": req.start_date,
            "end_date": req.end_date,
            "is_active": req.is_active,
            "created_at": now,
        }
        with self._lock:
            self._users.add(req.user_id)
            self._goals[goal_id] = record
        return UserGoalResponse(**record)

    def list_goals(
        self, user_id: UUID, active_only: bool = True
    ) -> list[UserGoalResponse]:
        with self._lock:
            matches = [
                UserGoalResponse(**g)
                for g in self._goals.values()
                if g["user_id"] == user_id and (not active_only or g["is_active"])
            ]
        return sorted(matches, key=lambda g: g.created_at, reverse=True)

    def get_daily_metrics(
        self, user_id: UUID, metric_date: date, timezone_name: str
    ) -> DailyMetricsResponse:
        try:
            tz = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid IANA timezone: {timezone_name}",
            ) from exc

        day_start_local = datetime(
            metric_date.year, metric_date.month, metric_date.day, 0, 0, 0, tzinfo=tz
        )
        day_end_local = datetime(
            metric_date.year,
            metric_date.month,
            metric_date.day,
            23,
            59,
            59,
            999999,
            tzinfo=tz,
        )
        day_start_utc = day_start_local.astimezone(timezone.utc)
        day_end_utc = day_end_local.astimezone(timezone.utc)

        with self._lock:
            user_events = [
                ev
                for ev in self._events_by_idempotency.values()
                if ev["user_id"] == user_id
                and not ev["is_afk"]
                and ev["end_time"] > day_start_utc
                and ev["start_time"] <= day_end_utc
            ]
            active_goals = [
                g
                for g in self._goals.values()
                if g["user_id"] == user_id
                and g["is_active"]
                and g["start_date"] <= metric_date
                and (g["end_date"] is None or g["end_date"] >= metric_date)
            ]

        cat_durations: dict[CategorySlug, float] = {
            slug: 0.0 for slug in ALL_CATEGORY_SLUGS
        }
        all_intervals: list[tuple[datetime, datetime]] = []
        desktop_intervals: list[tuple[datetime, datetime]] = []
        mobile_intervals: list[tuple[datetime, datetime]] = []
        productive_intervals: list[tuple[datetime, datetime]] = []
        hourly_productive_sec: dict[int, float] = {}

        sorted_events = sorted(user_events, key=lambda e: e["start_time"])
        context_switches = 0
        prev_app: str | None = None

        for ev in sorted_events:
            clipped_start = max(ev["start_time"], day_start_utc)
            clipped_end = min(ev["end_time"], day_end_utc)
            if clipped_end <= clipped_start:
                continue
            clipped_sec = (clipped_end - clipped_start).total_seconds()
            slug: CategorySlug = ev["category_slug"]
            cat_durations[slug] = round(cat_durations[slug] + clipped_sec, 3)

            all_intervals.append((clipped_start, clipped_end))
            if ev["platform"] in ("android", "ios"):
                mobile_intervals.append((clipped_start, clipped_end))
            else:
                desktop_intervals.append((clipped_start, clipped_end))

            if slug in PRODUCTIVE_SLUGS:
                productive_intervals.append((clipped_start, clipped_end))
                local_hour = clipped_start.astimezone(tz).hour
                hourly_productive_sec[local_hour] = (
                    hourly_productive_sec.get(local_hour, 0.0) + clipped_sec
                )

            if prev_app is not None and ev["app_name"] != prev_app:
                context_switches += 1
            prev_app = ev["app_name"]

        total_active_sec = min(86400.0, round(_merge_intervals(all_intervals), 3))
        desktop_active_sec = min(86400.0, round(_merge_intervals(desktop_intervals), 3))
        mobile_active_sec = min(86400.0, round(_merge_intervals(mobile_intervals), 3))
        overlap_sec = _compute_cross_platform_overlap_sec(
            desktop_intervals, mobile_intervals
        )

        # Build continuous productive focus sessions (gap threshold <= 300s)
        focus_sessions_sec: list[float] = []
        if productive_intervals:
            s_prod = sorted(productive_intervals, key=lambda p: (p[0], p[1]))
            cur_s, cur_e = s_prod[0]
            for nxt_s, nxt_e in s_prod[1:]:
                if (nxt_s - cur_e).total_seconds() <= 300.0:
                    if nxt_e > cur_e:
                        cur_e = nxt_e
                else:
                    focus_sessions_sec.append((cur_e - cur_s).total_seconds())
                    cur_s, cur_e = nxt_s, nxt_e
            focus_sessions_sec.append((cur_e - cur_s).total_seconds())

        focus_session_count = len(focus_sessions_sec)
        avg_focus_session_sec = (
            round(sum(focus_sessions_sec) / focus_session_count, 2)
            if focus_session_count > 0
            else 0.0
        )
        peak_study_hour = (
            max(hourly_productive_sec.items(), key=lambda kv: kv[1])[0]
            if hourly_productive_sec
            else None
        )

        productive_sec = (
            cat_durations["education"]
            + cat_durations["coding"]
            + cat_durations["productivity"]
        )
        productive_hours = productive_sec / 3600.0

        # Resolve target study hours from active user_goals (default reference = 4.0h)
        target_study_hours = 4.0
        for g in active_goals:
            if g["goal_type"] == "min_daily_hours":
                target_study_hours = max(0.25, float(g["target_value"]))
                break

        if len(sorted_events) == 0:
            breakdown = FocusScoreBreakdown(
                study_goal_ratio_component=0.0,
                deep_focus_continuity_component=0.0,
                low_switching_penalty_component=0.0,
                daily_goal_completion_component=0.0,
                total_focus_score=0.0,
                focus_band="Cần cải thiện",
            )
        else:
            c_study = round(min(1.0, productive_hours / target_study_hours) * 35.0, 2)
            c_continuity = (
                round(min(1.0, (avg_focus_session_sec / 60.0) / 45.0) * 30.0, 2)
                if productive_sec > 0
                else 0.0
            )
            active_hours = max(0.25, total_active_sec / 3600.0)
            switches_per_hour = context_switches / active_hours
            c_switching = round(
                max(0.0, 1.0 - min(1.0, switches_per_hour / 20.0)) * 20.0, 2
            )

            if active_goals:
                met = 0
                for g in active_goals:
                    if g["goal_type"] == "min_daily_hours":
                        if productive_hours >= float(g["target_value"]):
                            met += 1
                    elif g["goal_type"] == "max_daily_hours":
                        distract_h = (
                            cat_durations["social_media"]
                            + cat_durations["entertainment"]
                        ) / 3600.0
                        if distract_h <= float(g["target_value"]):
                            met += 1
                    elif g["goal_type"] == "min_focus_sessions":
                        if focus_session_count >= float(g["target_value"]):
                            met += 1
                    else:
                        if productive_hours >= target_study_hours:
                            met += 1
                c_goals = round((met / len(active_goals)) * 15.0, 2)
            else:
                c_goals = round(
                    min(1.0, productive_hours / target_study_hours) * 15.0, 2
                )

            total_score = round(
                min(100.0, max(0.0, c_study + c_continuity + c_switching + c_goals)), 2
            )
            breakdown = FocusScoreBreakdown(
                study_goal_ratio_component=c_study,
                deep_focus_continuity_component=c_continuity,
                low_switching_penalty_component=c_switching,
                daily_goal_completion_component=c_goals,
                total_focus_score=total_score,
                focus_band=_compute_focus_band(total_score),
            )

        return DailyMetricsResponse(
            user_id=user_id,
            metric_date=metric_date,
            timezone=timezone_name,
            total_active_sec=total_active_sec,
            category_durations_sec=cat_durations,
            desktop_active_sec=desktop_active_sec,
            mobile_active_sec=mobile_active_sec,
            multitasking_overlap_sec=overlap_sec,
            focus_session_count=focus_session_count,
            avg_focus_session_sec=avg_focus_session_sec,
            context_switch_count=context_switches,
            peak_study_hour=peak_study_hour,
            focus_score=breakdown.total_focus_score,
            focus_band=breakdown.focus_band,
            focus_breakdown=breakdown,
            event_count=len(sorted_events),
        )

    def export_user_data(self, user_id: UUID) -> PrivacyExportResponse:
        now = datetime.now(timezone.utc)
        with self._lock:
            devices = [
                dict(d)
                for (uid, _), d in self._devices_by_key.items()
                if uid == user_id
            ]
            events = [
                dict(ev)
                for ev in self._events_by_idempotency.values()
                if ev["user_id"] == user_id
            ]
            feedback = [
                dict(fb)
                for fb in self._feedback_by_idempotency.values()
                if fb["user_id"] == user_id
            ]
            goals = [
                dict(g) for g in self._goals.values() if g["user_id"] == user_id
            ]

        return PrivacyExportResponse(
            user_id=user_id,
            exported_at=now,
            devices=devices,
            events=events,
            feedback=feedback,
            goals=goals,
        )

    def erase_user_data(self, req: PrivacyEraseRequest) -> PrivacyEraseResponse:
        now = datetime.now(timezone.utc)
        with self._lock:
            user_existed = 1 if req.user_id in self._users else 0
            self._users.discard(req.user_id)

            dev_keys = [k for k in self._devices_by_key if k[0] == req.user_id]
            for k in dev_keys:
                self._devices_by_key.pop(k, None)

            ev_keys = [
                k
                for k, v in self._events_by_idempotency.items()
                if v["user_id"] == req.user_id
            ]
            for k in ev_keys:
                self._events_by_idempotency.pop(k, None)

            fb_keys = [
                k
                for k, v in self._feedback_by_idempotency.items()
                if v["user_id"] == req.user_id
            ]
            for k in fb_keys:
                self._feedback_by_idempotency.pop(k, None)

            rule_keys = [k for k in self._permanent_rules if k[0] == req.user_id]
            for k in rule_keys:
                self._permanent_rules.pop(k, None)

            goal_keys = [
                k for k, v in self._goals.items() if v["user_id"] == req.user_id
            ]
            for k in goal_keys:
                self._goals.pop(k, None)

        return PrivacyEraseResponse(
            user_id=req.user_id,
            erased_at=now,
            erasure_receipt_id=uuid4(),
            purged_counts={
                "users": user_existed,
                "devices": len(dev_keys),
                "events": len(ev_keys),
                "classification_feedback": len(fb_keys),
                "user_goals": len(goal_keys),
            },
        )


def get_repository(request: Request) -> LifeAnalyticsRepository:
    """FastAPI dependency returning the active storage repository."""
    return request.app.state.repo


def get_sanitizer(request: Request) -> PrivacySanitizer:
    """FastAPI dependency returning the active privacy sanitizer."""
    return request.app.state.sanitizer


def create_app(
    repo: LifeAnalyticsRepository | None = None,
    sanitizer: PrivacySanitizer | None = None,
) -> FastAPI:
    """Application factory creating the LifeAnalytics FastAPI backend."""
    application = FastAPI(
        title="LifeAnalytics Backend & Privacy API",
        description=(
            "Personal Data Intelligence Platform — Local-First, Privacy-First "
            "Ingestion, Gold Metrics & GDPR/Google Play Data Safety API."
        ),
        version="1.0.0",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:8501",
            "http://127.0.0.1:8501",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.repo = repo if repo is not None else InMemoryRepository()
    application.state.sanitizer = (
        sanitizer if sanitizer is not None else PrivacySanitizer()
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check(
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> HealthResponse:
        categories = active_repo.list_categories()
        return HealthResponse(
            storage_backend=active_repo.backend_name,
            categories_loaded=len(categories),
            timestamp=datetime.now(timezone.utc),
        )

    @application.get("/api/v1/categories", tags=["taxonomy"])
    def list_categories(
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> list[dict[str, Any]]:
        return active_repo.list_categories()

    @application.post(
        "/api/v1/devices/register",
        response_model=DeviceRegisterResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["devices"],
    )
    def register_device(
        payload: DeviceRegisterRequest,
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> DeviceRegisterResponse:
        return active_repo.register_device(payload)

    @application.post(
        "/api/v1/events/ingest",
        response_model=BatchEventIngestResponse,
        status_code=status.HTTP_200_OK,
        tags=["ingestion"],
    )
    def ingest_events(
        payload: BatchEventIngestRequest,
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
        active_sanitizer: PrivacySanitizer = Depends(get_sanitizer),
    ) -> BatchEventIngestResponse:
        return active_repo.ingest_batch(payload, active_sanitizer)

    @application.post(
        "/api/v1/feedback",
        response_model=ClassificationFeedbackResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["classification"],
    )
    def submit_classification_feedback(
        payload: ClassificationFeedbackRequest,
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> ClassificationFeedbackResponse:
        return active_repo.record_feedback(payload)

    @application.get("/api/v1/feedback", tags=["classification"])
    def get_classification_feedback(
        user_id: UUID = Query(...),
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> list[dict[str, Any]]:
        return active_repo.list_feedback(user_id)

    @application.post(
        "/api/v1/goals",
        response_model=UserGoalResponse,
        status_code=status.HTTP_201_CREATED,
        tags=["goals"],
    )
    def create_user_goal(
        payload: UserGoalCreateRequest,
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> UserGoalResponse:
        return active_repo.create_goal(payload)

    @application.get(
        "/api/v1/goals",
        response_model=list[UserGoalResponse],
        tags=["goals"],
    )
    def get_user_goals(
        user_id: UUID = Query(...),
        active_only: bool = Query(default=True),
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> list[UserGoalResponse]:
        return active_repo.list_goals(user_id=user_id, active_only=active_only)

    @application.get(
        "/api/v1/analytics/daily",
        response_model=DailyMetricsResponse,
        tags=["analytics"],
    )
    def get_daily_analytics(
        user_id: UUID = Query(...),
        metric_date: date = Query(...),
        timezone_name: str = Query(default="Asia/Ho_Chi_Minh"),
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> DailyMetricsResponse:
        return active_repo.get_daily_metrics(
            user_id=user_id,
            metric_date=metric_date,
            timezone_name=timezone_name,
        )

    @application.get(
        "/api/v1/privacy/export",
        response_model=PrivacyExportResponse,
        tags=["privacy"],
    )
    def export_user_data_endpoint(
        user_id: UUID = Query(...),
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> PrivacyExportResponse:
        return active_repo.export_user_data(user_id)

    @application.post(
        "/api/v1/privacy/erase-user-data",
        response_model=PrivacyEraseResponse,
        status_code=status.HTTP_200_OK,
        tags=["privacy"],
    )
    def erase_user_data_endpoint(
        payload: PrivacyEraseRequest,
        active_repo: LifeAnalyticsRepository = Depends(get_repository),
    ) -> PrivacyEraseResponse:
        return active_repo.erase_user_data(payload)

    return application


app = create_app()
