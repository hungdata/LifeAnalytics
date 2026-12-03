"""Comprehensive pytest suite for LifeAnalytics Backend, Privacy & PostgreSQL DDL."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.main import create_app
from backend.app.privacy import (
    PrivacySanitizer,
    is_excluded_app,
    sanitize_url,
    sanitize_window_title,
)
from backend.app.schemas import (
    PrivacyEraseRequest,
    RawEventItem,
    UserGoalCreateRequest,
)

SCHEMA_SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"

EXPECTED_12_TABLES = {
    "users",
    "devices",
    "raw_events",
    "activity_events",
    "activity_categories",
    "classification_feedback",
    "focus_sessions",
    "daily_metrics",
    "weekly_metrics",
    "user_goals",
    "predictions",
    "insights",
}


def test_schema_sql_contains_all_12_tables_and_strict_constraints() -> None:
    """Verify schema.sql defines all 12 core tables and seeds ONLY activity_categories."""
    assert SCHEMA_SQL_PATH.exists(), f"Missing schema file: {SCHEMA_SQL_PATH}"
    sql_text = SCHEMA_SQL_PATH.read_text(encoding="utf-8")

    discovered_tables = set(
        re.findall(
            r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-zA-Z_][a-zA-Z0-9_]*)",
            sql_text,
            flags=re.IGNORECASE,
        )
    )
    assert discovered_tables == EXPECTED_12_TABLES

    # Key production DDL invariants
    assert "TIMESTAMPTZ" in sql_text
    assert "end_time >= start_time" in sql_text
    assert "duration_sec >= 0" in sql_text
    assert "idempotency_key" in sql_text
    assert "(user_id, start_time DESC)" in sql_text

    # Strict Real Data policy: INSERT statements may ONLY target activity_categories
    insert_targets = [
        t.lower()
        for t in re.findall(
            r"INSERT\s+INTO\s+([a-zA-Z_][a-zA-Z0-9_]*)",
            sql_text,
            flags=re.IGNORECASE,
        )
    ]
    assert insert_targets == ["activity_categories"]


def test_pydantic_v2_validation_and_aliases() -> None:
    """Verify temporal ordering, duration computation, aliases, and goal checks."""
    # Valid item using collector alias keys (event_uid, start_ts, end_ts, app, title)
    item = RawEventItem.model_validate(
        {
            "event_uid": "unit_test_evt_0001",
            "source": "aw-watcher-window",
            "start_ts": "2026-05-10T02:00:00Z",
            "end_ts": "2026-05-10T02:30:00Z",
            "app": "VS Code",
            "title": "unit_test_module.py",
        }
    )
    assert item.idempotency_key == "unit_test_evt_0001"
    assert item.duration_sec == 1800.0
    assert item.app_name == "VS Code"

    # Reject inverted interval (end_time < start_time)
    with pytest.raises(ValidationError, match="end_time"):
        RawEventItem(
            idempotency_key="unit_test_evt_invalid_time",
            source="aw-watcher-window",
            start_time=datetime(2026, 5, 10, 10, 0, tzinfo=timezone.utc),
            end_time=datetime(2026, 5, 10, 9, 59, tzinfo=timezone.utc),
            app_name="VS Code",
        )

    # Reject goal where end_date < start_date
    with pytest.raises(ValidationError, match="end_date"):
        UserGoalCreateRequest(
            user_id=uuid4(),
            goal_type="min_daily_hours",
            title="Unit test study target",
            target_value=4.0,
            start_date=date(2026, 5, 10),
            end_date=date(2026, 5, 1),
        )

    # Reject erasure without exact confirmation phrase
    with pytest.raises(ValidationError):
        PrivacyEraseRequest(
            user_id=uuid4(),
            confirmation_phrase="WRONG_PHRASE",  # type: ignore[arg-type]
        )


def test_privacy_sanitizer_scrubs_oauth_tokens_emails_paths_and_blacklists() -> None:
    """Verify URL secrets, emails, phone patterns, paths, and sensitive apps are stripped."""
    raw_url = (
        "https://www.coursera.org/learn/ml-foundations?"
        "module=2&access_token=unit_test_oauth_secret_999&code=oauth_code_abc#id_token=frag_tok"
    )
    clean_url, domain, url_redactions = sanitize_url(raw_url)
    assert domain == "coursera.org"
    assert clean_url is not None
    assert "module=2" in clean_url
    assert "unit_test_oauth_secret_999" not in clean_url
    assert "oauth_code_abc" not in clean_url
    assert "frag_tok" not in clean_url
    assert "url_query_secret" in url_redactions
    assert "url_fragment_stripped" in url_redactions

    # Synthetic RFC 2606 .invalid probe + zeroed phone + local path + .env filename
    synthetic_title = (
        "Terminal - /Users/unit_test_host/workspace/.env - "
        "contact unit_test_probe@example.invalid or +84000000000 "
        "api_key=unit_test_inline_secret_value"
    )
    clean_title, title_redactions = sanitize_window_title(synthetic_title)
    assert clean_title is not None
    assert "unit_test_probe@example.invalid" not in clean_title
    assert "+84000000000" not in clean_title
    assert "unit_test_host" not in clean_title
    assert ".env" not in clean_title
    assert "unit_test_inline_secret_value" not in clean_title
    assert "[REDACTED_EMAIL]" in clean_title
    assert "[REDACTED_PHONE]" in clean_title
    assert "[REDACTED_USER]" in clean_title
    assert "[REDACTED_SENSITIVE_FILE]" in clean_title
    assert "email_address" in title_redactions

    # Blacklisted apps & private browsing windows
    sanitizer = PrivacySanitizer(custom_excluded_apps=["internal-vault-app"])
    assert is_excluded_app("1Password 8") is True
    assert is_excluded_app("com.vietcombank.mobile") is True
    assert is_excluded_app("Chrome", window_title="Docs - Google Chrome (Incognito)") is True

    excluded_res = sanitizer.sanitize_event(
        app_name="1Password",
        window_title="Vault unlock screen",
        url="https://my.1password.com/signin?token=secret123",
    )
    assert excluded_res.is_excluded is True
    assert excluded_res.sanitized_title is None
    assert excluded_res.sanitized_url is None
    assert excluded_res.domain is None


def test_idempotent_event_ingestion_and_deduplication() -> None:
    """Verify intra-batch and cross-batch idempotency via idempotency_key."""
    client = TestClient(create_app())
    test_user_id = str(uuid4())
    test_device_id = str(uuid4())

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["categories_loaded"] == 7

    batch_payload = {
        "user_id": test_user_id,
        "device_id": test_device_id,
        "platform": "macos",
        "events": [
            {
                "idempotency_key": "idem_unit_test_key_alpha_01",
                "source": "aw-watcher-web",
                "start_time": "2026-05-10T08:00:00Z",
                "end_time": "2026-05-10T08:45:00Z",
                "app_name": "Google Chrome",
                "window_title": "Kafka Documentation - Apache Kafka",
                "url": "https://kafka.apache.org/documentation/?token=unit_test_secret_tok",
            },
            # Intra-batch duplicate of the exact same idempotency_key
            {
                "idempotency_key": "idem_unit_test_key_alpha_01",
                "source": "aw-watcher-web",
                "start_time": "2026-05-10T08:00:00Z",
                "end_time": "2026-05-10T08:45:00Z",
                "app_name": "Google Chrome",
                "window_title": "Kafka Documentation - Apache Kafka",
                "url": "https://kafka.apache.org/documentation/?token=unit_test_secret_tok",
            },
            # Blacklisted password manager event
            {
                "idempotency_key": "idem_unit_test_key_excluded_02",
                "source": "aw-watcher-window",
                "start_time": "2026-05-10T08:45:00Z",
                "end_time": "2026-05-10T08:46:00Z",
                "app_name": "Bitwarden",
                "window_title": "Vault",
            },
        ],
    }

    first_resp = client.post("/api/v1/events/ingest", json=batch_payload)
    assert first_resp.status_code == 200
    body_1 = first_resp.json()
    assert body_1["received_count"] == 3
    assert body_1["inserted_count"] == 1
    assert body_1["duplicate_count"] == 1
    assert body_1["excluded_count"] == 1
    assert "unit_test_secret_tok" not in (body_1["results"][0]["sanitized_url"] or "")
    assert body_1["results"][0]["domain"] == "kafka.apache.org"

    # Retry identical batch (simulating offline queue retry after network timeout)
    retry_resp = client.post("/api/v1/events/ingest", json=batch_payload)
    assert retry_resp.status_code == 200
    body_2 = retry_resp.json()
    assert body_2["inserted_count"] == 0
    assert body_2["duplicate_count"] == 2
    assert body_2["excluded_count"] == 1


def test_feedback_goals_daily_analytics_and_privacy_erasure() -> None:
    """Verify cross-device interval union, Focus Score bounds, export, and right-to-erasure."""
    client = TestClient(create_app())
    test_user_id = str(uuid4())
    desktop_device_id = str(uuid4())
    mobile_device_id = str(uuid4())

    # Register collector device
    reg_resp = client.post(
        "/api/v1/devices/register",
        json={
            "user_id": test_user_id,
            "device_fingerprint_hash": "sha256_unit_test_device_hash_001",
            "device_name": "UnitTest_Desktop_Collector",
            "platform": "macos",
            "collector_type": "activitywatch",
        },
    )
    assert reg_resp.status_code == 201

    # Submit permanent classification feedback override
    fb_resp = client.post(
        "/api/v1/feedback",
        json={
            "user_id": test_user_id,
            "idempotency_key": "fb_unit_test_override_01",
            "app_name": "CustomResearchReader",
            "previous_category": "Other",
            "corrected_category": "Education",
            "apply_as_permanent_rule": True,
        },
    )
    assert fb_resp.status_code == 201
    assert fb_resp.json()["corrected_category"] == "education"

    # Create daily study goal (2 hours)
    goal_resp = client.post(
        "/api/v1/goals",
        json={
            "user_id": test_user_id,
            "category": "Education",
            "goal_type": "min_daily_hours",
            "title": "Unit test study block",
            "target_value": 2.0,
            "unit": "hours",
            "start_date": "2026-05-10",
        },
    )
    assert goal_resp.status_code == 201

    # Ingest 60m desktop Education (09:00-10:00 ICT -> 02:00-03:00 UTC)
    client.post(
        "/api/v1/events/ingest",
        json={
            "user_id": test_user_id,
            "device_id": desktop_device_id,
            "platform": "macos",
            "events": [
                {
                    "idempotency_key": "unit_test_desktop_60m",
                    "source": "aw-watcher-window",
                    "start_time": "2026-05-10T02:00:00Z",
                    "end_time": "2026-05-10T03:00:00Z",
                    "app_name": "CustomResearchReader",
                    "window_title": "Distributed Systems Chapter 4",
                }
            ],
        },
    )

    # Ingest overlapping 20m mobile Social Media (09:20-09:40 ICT -> 02:20-02:40 UTC)
    client.post(
        "/api/v1/events/ingest",
        json={
            "user_id": test_user_id,
            "device_id": mobile_device_id,
            "platform": "android",
            "events": [
                {
                    "idempotency_key": "unit_test_mobile_overlap_20m",
                    "source": "android_usagestats",
                    "start_time": "2026-05-10T02:20:00Z",
                    "end_time": "2026-05-10T02:40:00Z",
                    "app_name": "TikTok",
                    "window_title": "Feed",
                }
            ],
        },
    )

    # Query Gold-layer daily metrics: 60m + 20m overlapping MUST equal 3600s wall-clock, 1200s overlap
    metrics_resp = client.get(
        "/api/v1/analytics/daily",
        params={
            "user_id": test_user_id,
            "metric_date": "2026-05-10",
            "timezone_name": "Asia/Ho_Chi_Minh",
        },
    )
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()
    assert metrics["total_active_sec"] == 3600.0
    assert metrics["multitasking_overlap_sec"] == 1200.0
    assert metrics["category_durations_sec"]["education"] == 3600.0
    assert metrics["category_durations_sec"]["social_media"] == 1200.0
    assert 0.0 <= metrics["focus_score"] <= 100.0
    assert metrics["peak_study_hour"] == 9

    # Verify GDPR / Google Play export
    export_before = client.get(
        "/api/v1/privacy/export", params={"user_id": test_user_id}
    )
    assert export_before.status_code == 200
    assert len(export_before.json()["events"]) == 2
    assert len(export_before.json()["goals"]) == 1

    # Execute Right-to-Erasure
    erase_resp = client.post(
        "/api/v1/privacy/erase-user-data",
        json={
            "user_id": test_user_id,
            "confirmation_phrase": "ERASE_ALL_MY_DATA",
            "reason": "Automated unit test verification",
        },
    )
    assert erase_resp.status_code == 200
    erase_data = erase_resp.json()
    assert erase_data["status"] == "erased"
    assert erase_data["purged_counts"]["events"] == 2
    assert erase_data["purged_counts"]["user_goals"] == 1

    # Confirm zero residual user records remain after erasure
    export_after = client.get(
        "/api/v1/privacy/export", params={"user_id": test_user_id}
    )
    assert export_after.status_code == 200
    assert export_after.json()["events"] == []
    assert export_after.json()["devices"] == []
    assert export_after.json()["feedback"] == []
    assert export_after.json()["goals"] == []
