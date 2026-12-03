"""Comprehensive Pytest Suite for LifeAnalytics Data Engineering Pipeline.

NOTE ON STRICT REAL DATA RULE:
No fake user profiles, fake social accounts, or fabricated database records are
used anywhere in this suite. All interval algebra tests strictly evaluate pure
mathematical interval cleaning, deduplication, and sweep-line union logic using
minimal synthetic intervals explicitly named `unit_test_interval_*`.
"""

from __future__ import annotations

import pytest

from data_pipeline.airflow_dags.medallion_pipeline_dag import (
    DAG_ID,
    run_medallion_pipeline_once,
)
from data_pipeline.cleaning.afk_cleaner import SmartAFKCleaner
from data_pipeline.collector.activitywatch_client import (
    DEFAULT_ACTIVITYWATCH_URL,
    ActivityWatchClient,
    IncrementalCursor,
    normalize_aw_event,
)
from data_pipeline.fusion.interval_merger import (
    CrossDeviceIntervalMerger,
    sweep_line_merge_intervals,
)


def test_activitywatch_default_endpoint_and_graceful_offline() -> None:
    """Client must target localhost:5600/api/0 by default and handle offline gracefully."""
    default_client = ActivityWatchClient()
    assert default_client.base_url == DEFAULT_ACTIVITYWATCH_URL

    offline_client = ActivityWatchClient(
        base_url="http://127.0.0.1:59999/api/0",
        timeout_sec=0.2,
        max_retries=0,
    )
    health = offline_client.healthcheck()
    assert health["online"] is False
    assert health["error"] is not None

    batch = offline_client.sync_incremental(graceful_offline=True)
    assert batch.online is False
    assert batch.events == []
    assert batch.discovered_buckets == []


def test_activitywatch_event_normalization_and_incremental_cursor() -> None:
    """Raw watcher JSON must normalize into canonical 10-field dictionary with deterministic UID."""
    unit_test_interval_raw = {
        "id": 101,
        "timestamp": "2026-05-10T08:00:00.000Z",
        "duration": 900.0,
        "data": {
            "project": "LifeAnalytics",
            "file": "interval_merger.py",
            "language": "python",
        },
    }
    bucket_meta = {"client": "aw-watcher-vscode", "hostname": "unit-test-desktop"}
    norm_1 = normalize_aw_event(
        unit_test_interval_raw,
        bucket_id="aw-watcher-vscode_unit-test-desktop",
        bucket_meta=bucket_meta,
    )
    norm_2 = normalize_aw_event(
        unit_test_interval_raw,
        bucket_id="aw-watcher-vscode_unit-test-desktop",
        bucket_meta=bucket_meta,
    )

    required_keys = {
        "event_uid",
        "source",
        "device",
        "start_ts",
        "end_ts",
        "duration_sec",
        "app",
        "title",
        "url",
        "is_afk",
    }
    assert required_keys.issubset(norm_1.keys())
    assert norm_1["event_uid"] == norm_2["event_uid"]
    assert norm_1["source"] == "aw-watcher-vscode"
    assert norm_1["app"] == "VS Code"
    assert norm_1["duration_sec"] == pytest.approx(900.0)
    assert norm_1["is_afk"] is False

    cursor = IncrementalCursor(lookback_overlap_sec=60)
    bucket_id = "aw-watcher-window_unit-test-desktop"
    _, first_end = cursor.get_window(bucket_id)
    cursor.advance(bucket_id, first_end)
    restored = IncrementalCursor.from_dict(cursor.to_dict())
    second_start, _ = restored.get_window(bucket_id)
    assert (first_end - second_start).total_seconds() == pytest.approx(60.0)


def test_smart_afk_subtraction_coding_60m_minus_20m_afk_equals_40m() -> None:
    """60m active coding with 20m True AFK in the middle must yield exact 40m (2400s)."""
    cleaner = SmartAFKCleaner(max_passive_window_sec=1800.0)

    unit_test_interval_coding_60m = {
        "source": "aw-watcher-vscode",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T09:00:00Z",
        "end_ts": "2026-05-10T10:00:00Z",
        "duration_sec": 3600.0,
        "app": "VS Code",
        "title": "data_pipeline — python",
        "url": None,
        "is_afk": False,
    }
    unit_test_interval_afk_20m = {
        "source": "aw-watcher-afk",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T09:20:00Z",
        "end_ts": "2026-05-10T09:40:00Z",
        "duration_sec": 1200.0,
        "app": "system-afk",
        "title": "afk",
        "url": None,
        "is_afk": True,
    }

    report = cleaner.clean_events([unit_test_interval_coding_60m, unit_test_interval_afk_20m])

    assert report.total_active_duration_sec == pytest.approx(2400.0)
    assert report.total_subtracted_afk_sec == pytest.approx(1200.0)
    assert len(report.cleaned_events) == 2
    assert report.cleaned_events[0]["duration_sec"] == pytest.approx(1200.0)
    assert report.cleaned_events[1]["duration_sec"] == pytest.approx(1200.0)


def test_smart_afk_passive_learning_lecture_preserved() -> None:
    """Passive Learning whitelist (Coursera lecture / PDF) must preserve idle window <= max_passive_window_sec."""
    cleaner = SmartAFKCleaner(max_passive_window_sec=1800.0)  # 30 minutes max passive window

    unit_test_interval_lecture_60m = {
        "source": "aw-watcher-web",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T14:00:00Z",
        "end_ts": "2026-05-10T15:00:00Z",
        "duration_sec": 3600.0,
        "app": "Chrome",
        "title": "Coursera - Distributed Systems Lecture 3",
        "url": "https://www.coursera.org/learn/distributed-systems/lecture/3",
        "is_afk": False,
    }
    unit_test_interval_passive_afk_20m = {
        "source": "aw-watcher-afk",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T14:15:00Z",
        "end_ts": "2026-05-10T14:35:00Z",
        "duration_sec": 1200.0,
        "app": "system-afk",
        "title": "afk",
        "url": None,
        "is_afk": True,
    }

    report = cleaner.clean_events(
        [unit_test_interval_lecture_60m, unit_test_interval_passive_afk_20m]
    )

    assert report.total_active_duration_sec == pytest.approx(3600.0)
    assert report.total_subtracted_afk_sec == pytest.approx(0.0)
    assert report.total_passive_preserved_sec == pytest.approx(1200.0)
    assert len(report.cleaned_events) == 1
    assert report.cleaned_events[0]["is_passive_learning"] is True

    # Verify cap: 45m AFK on a 60m lecture with 30m max passive window subtracts excess 15m (900s)
    unit_test_interval_excess_afk_45m = {
        "source": "aw-watcher-afk",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T14:15:00Z",
        "end_ts": "2026-05-10T15:00:00Z",
        "duration_sec": 2700.0,
        "app": "system-afk",
        "title": "afk",
        "url": None,
        "is_afk": True,
    }
    capped_report = cleaner.clean_events(
        [unit_test_interval_lecture_60m, unit_test_interval_excess_afk_45m]
    )
    assert capped_report.total_active_duration_sec == pytest.approx(2700.0)
    assert capped_report.total_passive_preserved_sec == pytest.approx(1800.0)
    assert capped_report.total_subtracted_afk_sec == pytest.approx(900.0)


def test_deduplication_timezone_and_late_watermark_reconciliation() -> None:
    """Verify exact/heartbeat deduplication, Asia/Ho_Chi_Minh date boundary, and invalid filtering."""
    cleaner = SmartAFKCleaner(local_tz_name="Asia/Ho_Chi_Minh")

    # 17:30 UTC == 00:30 next day in Asia/Ho_Chi_Minh (+07:00)
    unit_test_interval_hb_short = {
        "source": "aw-watcher-window",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T17:30:00Z",
        "end_ts": "2026-05-10T17:40:00Z",
        "duration_sec": 600.0,
        "app": "Terminal",
        "title": "pytest",
        "url": None,
        "is_afk": False,
    }
    unit_test_interval_hb_extended = {
        "source": "aw-watcher-window",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T17:30:00Z",
        "end_ts": "2026-05-10T18:00:00Z",
        "duration_sec": 1800.0,
        "app": "Terminal",
        "title": "pytest",
        "url": None,
        "is_afk": False,
    }
    unit_test_interval_negative = {
        "source": "aw-watcher-window",
        "device": "unit-test-desktop",
        "start_ts": "2026-05-10T18:10:00Z",
        "end_ts": "2026-05-10T18:05:00Z",
        "duration_sec": -300.0,
        "app": "Terminal",
        "title": "corrupt",
        "url": None,
        "is_afk": False,
    }

    report = cleaner.clean_events(
        [
            unit_test_interval_hb_short,
            unit_test_interval_hb_extended,
            dict(unit_test_interval_hb_extended),
            unit_test_interval_negative,
        ]
    )

    assert report.dropped_invalid_count == 1
    assert report.deduplicated_count == 2
    assert len(report.cleaned_events) == 1
    assert report.cleaned_events[0]["duration_sec"] == pytest.approx(1800.0)
    assert report.cleaned_events[0]["local_date"] == "2026-05-11"

    # Watermark late reconciliation test
    reconciled = cleaner.reconcile_late_events(
        events=[
            unit_test_interval_hb_extended,
            {
                "source": "android-usagestats",
                "device": "unit-test-mobile",
                "start_ts": "2026-05-01T08:00:00Z",
                "end_ts": "2026-05-01T08:15:00Z",
                "duration_sec": 900.0,
                "app": "AnkiDroid",
                "title": "Flashcards",
                "url": None,
                "is_afk": False,
            },
        ],
        watermark_utc="2026-05-11T00:00:00Z",
        allowed_lateness_hours=48.0,
    )
    assert len(reconciled.late_accepted_events) == 1
    assert reconciled.reprocess_local_dates == ["2026-05-11"]
    assert len(reconciled.quarantined_events) == 1


def test_cross_device_interval_merging_60m_macbook_plus_20m_android_overlap() -> None:
    """60m MacBook Education/Coding + 20m overlapping Android Social Media -> 60m union + 20m flagged overlap."""
    merger = CrossDeviceIntervalMerger(session_gap_threshold_sec=300.0)

    unit_test_interval_macbook_60m = {
        "event_uid": "unit_test_interval_mac_1",
        "source": "aw-watcher-vscode",
        "device": "unit-test-macbook",
        "device_type": "desktop",
        "start_ts": "2026-05-10T12:00:00Z",
        "end_ts": "2026-05-10T13:00:00Z",
        "duration_sec": 3600.0,
        "app": "VS Code",
        "title": "LifeAnalytics — interval_merger.py",
        "url": None,
        "category": "Coding",
        "is_afk": False,
    }
    unit_test_interval_android_20m = {
        "event_uid": "unit_test_interval_and_1",
        "source": "android-usagestats",
        "device": "unit-test-android",
        "device_type": "mobile",
        "start_ts": "2026-05-10T12:20:00Z",
        "end_ts": "2026-05-10T12:40:00Z",
        "duration_sec": 1200.0,
        "app": "TikTok",
        "title": "com.zhiliaoapp.musically",
        "url": None,
        "category": "Social Media",
        "is_afk": False,
    }

    fusion = merger.fuse_events([unit_test_interval_macbook_60m, unit_test_interval_android_20m])

    # Naive sum is 80m (4800s), merged wall-clock active union MUST be exact 60m (3600s)
    assert fusion.raw_unmerged_duration_sec == pytest.approx(4800.0)
    assert fusion.wall_clock_active_sec == pytest.approx(3600.0)
    assert fusion.deduplicated_overlap_sec == pytest.approx(1200.0)
    assert fusion.cross_device_overlap_sec == pytest.approx(1200.0)
    assert fusion.multitasking_overlap_sec == pytest.approx(1200.0)

    # Timeline splits cleanly into [12:00-12:20], [12:20-12:40 overlap], [12:40-13:00]
    assert len(fusion.timeline_segments) == 3
    overlap_slices = [s for s in fusion.timeline_segments if s["is_multitasking_overlap"]]
    assert len(overlap_slices) == 1
    assert overlap_slices[0]["duration_sec"] == pytest.approx(1200.0)

    # Focus session covers the 60m block with 20m multitasking overlap & 1 interruption recorded
    assert len(fusion.focus_sessions) == 1
    sess = fusion.focus_sessions[0]
    assert sess["net_focus_sec"] == pytest.approx(3600.0)
    assert sess["pure_uninterrupted_focus_sec"] == pytest.approx(2400.0)
    assert sess["multitasking_overlap_sec"] == pytest.approx(1200.0)
    assert sess["interruption_count"] == 1


def test_sweep_line_union_and_medallion_end_to_end_blueprint() -> None:
    """Verify O(N log N) sweep-line union with partial overlap and Bronze->Silver->Gold rollup."""
    from data_pipeline.collector.activitywatch_client import parse_iso_utc

    spans = [
        (parse_iso_utc("2026-05-10T01:00:00Z"), parse_iso_utc("2026-05-10T02:00:00Z")),
        (parse_iso_utc("2026-05-10T01:45:00Z"), parse_iso_utc("2026-05-10T02:15:00Z")),
    ]
    merged, total_sec = sweep_line_merge_intervals(spans)
    assert len(merged) == 1
    assert total_sec == pytest.approx(4500.0)  # 75 minutes

    unit_test_interval_batch = [
        {
            "source": "aw-watcher-web",
            "device": "unit-test-macbook",
            "start_ts": "2026-05-10T02:00:00Z",
            "end_ts": "2026-05-10T03:00:00Z",
            "duration_sec": 3600.0,
            "app": "Chrome",
            "title": "Apache Kafka Documentation",
            "url": "https://kafka.apache.org/documentation/",
            "is_afk": False,
        },
        {
            "source": "android-usagestats",
            "device": "unit-test-android",
            "start_ts": "2026-05-10T02:30:00Z",
            "end_ts": "2026-05-10T02:45:00Z",
            "duration_sec": 900.0,
            "app": "Facebook",
            "title": "com.facebook.katana",
            "url": None,
            "is_afk": False,
        },
    ]

    pipeline_out = run_medallion_pipeline_once(
        external_raw_events=unit_test_interval_batch,
        aw_base_url="http://127.0.0.1:59999/api/0",
    )
    assert pipeline_out["dag_id"] == DAG_ID
    assert pipeline_out["silver"]["wall_clock_active_sec"] == pytest.approx(3600.0)
    assert pipeline_out["silver"]["multitasking_overlap_sec"] == pytest.approx(900.0)
    assert len(pipeline_out["gold"]["daily_metrics"]) == 1
    assert pipeline_out["gold"]["daily_metrics"][0]["wall_clock_active_sec"] == pytest.approx(3600.0)
    assert len(pipeline_out["gold"]["weekly_metrics"]) == 1


def test_sessionization_micro_break_bridging_vs_long_gap_split() -> None:
    """Two focus intervals 3m apart (<= 5m threshold) merge into 1 session; 15m gap splits into 2."""
    merger = CrossDeviceIntervalMerger(session_gap_threshold_sec=300.0, min_session_duration_sec=60.0)

    unit_test_interval_focus_1 = {
        "source": "aw-watcher-vscode",
        "device": "unit-test-macbook",
        "start_ts": "2026-05-10T08:00:00Z",
        "end_ts": "2026-05-10T08:25:00Z",
        "duration_sec": 1500.0,
        "app": "VS Code",
        "title": "afk_cleaner.py",
        "url": None,
        "category": "Coding",
        "is_afk": False,
    }
    # 3-minute micro-break [08:25 -> 08:28] <= 300s bridges into session 1
    unit_test_interval_focus_2 = {
        "source": "aw-watcher-vscode",
        "device": "unit-test-macbook",
        "start_ts": "2026-05-10T08:28:00Z",
        "end_ts": "2026-05-10T08:50:00Z",
        "duration_sec": 1320.0,
        "app": "VS Code",
        "title": "afk_cleaner.py",
        "url": None,
        "category": "Coding",
        "is_afk": False,
    }
    # 15-minute break [08:50 -> 09:05] > 300s starts session 2
    unit_test_interval_focus_3 = {
        "source": "aw-watcher-web",
        "device": "unit-test-macbook",
        "start_ts": "2026-05-10T09:05:00Z",
        "end_ts": "2026-05-10T09:35:00Z",
        "duration_sec": 1800.0,
        "app": "Chrome",
        "title": "PostgreSQL Partitioning Documentation",
        "url": "https://www.postgresql.org/docs/current/ddl-partitioning.html",
        "category": "Education",
        "is_afk": False,
    }

    fusion = merger.fuse_events(
        [unit_test_interval_focus_1, unit_test_interval_focus_2, unit_test_interval_focus_3]
    )
    assert len(fusion.focus_sessions) == 2
    assert fusion.focus_sessions[0]["net_focus_sec"] == pytest.approx(2820.0)
    assert fusion.focus_sessions[0]["wall_duration_sec"] == pytest.approx(3000.0)
    assert fusion.focus_sessions[1]["net_focus_sec"] == pytest.approx(1800.0)


def test_intra_device_watcher_priority_without_double_counting() -> None:
    """Simultaneous window + web watchers on the same desktop must resolve to web URL without double-counting."""
    merger = CrossDeviceIntervalMerger()

    unit_test_interval_window = {
        "source": "aw-watcher-window",
        "device": "unit-test-macbook",
        "start_ts": "2026-05-10T10:00:00Z",
        "end_ts": "2026-05-10T10:30:00Z",
        "duration_sec": 1800.0,
        "app": "Google Chrome",
        "title": "New Tab",
        "url": None,
        "category": "Other",
        "is_afk": False,
    }
    unit_test_interval_web = {
        "source": "aw-watcher-web",
        "device": "unit-test-macbook",
        "start_ts": "2026-05-10T10:00:00Z",
        "end_ts": "2026-05-10T10:30:00Z",
        "duration_sec": 1800.0,
        "app": "Chrome",
        "title": "MIT 6.824 Distributed Systems Lecture",
        "url": "https://ocw.mit.edu/courses/6-824/",
        "category": "Education",
        "is_afk": False,
    }

    fusion = merger.fuse_events([unit_test_interval_window, unit_test_interval_web])
    assert fusion.wall_clock_active_sec == pytest.approx(1800.0)
    assert fusion.cross_device_overlap_sec == pytest.approx(0.0)
    assert len(fusion.timeline_segments) == 1
    assert fusion.timeline_segments[0]["category"] == "Education"

