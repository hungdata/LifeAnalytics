"""Apache Airflow Medallion Lakehouse DAG Blueprint for LifeAnalytics.

Orchestrates the 3-stage Medallion Data Engineering Pipeline:
  1. Bronze Layer (`bronze_ingest_raw`):
     Incremental pull from ActivityWatch (`http://localhost:5600/api/0`) +
     Kafka/API landing events -> immutable Parquet partitions on MinIO S3
     (`s3://life-analytics/bronze/dt=YYYY-MM-DD/`).
  2. Silver Layer (`silver_clean_fuse_classify`):
     Timezone normalization (`UTC` & `Asia/Ho_Chi_Minh`), deduplication,
     late-arriving watermark reconciliation, Smart AFK subtraction (preserving
     Passive Learning lectures/PDFs), 3-Tier activity classification hook,
     and O(N log N) Cross-Device Interval Fusion (`focus_sessions` +
     `is_multitasking_overlap`).
  3. Gold Layer (`gold_aggregate_metrics`):
     Daily & ISO-weekly behavioral rollups (`daily_metrics`, `weekly_metrics`)
     prepared for idempotent UPSERT into PostgreSQL 16 (MVP) or ClickHouse
     `ReplacingMergeTree` (OLAP scale-out).

Designed to load natively inside Apache Airflow (`airflow-standalone` container)
while remaining importable and testable in lightweight local Python environments
where `apache-airflow` is not installed.
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

import pandas as pd

from data_pipeline.cleaning.afk_cleaner import DEFAULT_LOCAL_TZ, SmartAFKCleaner
from data_pipeline.collector.activitywatch_client import (
    ActivityWatchClient,
    IncrementalCursor,
    parse_iso_utc,
)
from data_pipeline.fusion.interval_merger import CrossDeviceIntervalMerger

logger = logging.getLogger(__name__)

DAG_ID = "life_analytics_medallion_pipeline"
DEFAULT_BRONZE_BUCKET = os.getenv("MINIO_BRONZE_BUCKET", "s3://life-analytics/bronze")
DEFAULT_SILVER_BUCKET = os.getenv("MINIO_SILVER_BUCKET", "s3://life-analytics/silver")


def extract_bronze_raw(
    aw_base_url: str | None = None,
    cursor_state: dict[str, Any] | None = None,
    external_raw_events: list[dict[str, Any]] | None = None,
    parquet_output_dir: str | None = None,
) -> dict[str, Any]:
    """Bronze Stage: Collect raw ActivityWatch & external client events without mutation."""
    cursor = IncrementalCursor.from_dict(cursor_state or {})
    client = ActivityWatchClient(base_url=aw_base_url)
    sync_res = client.sync_incremental(cursor=cursor, graceful_offline=True)

    bronze_events = list(sync_res.events)
    if external_raw_events:
        bronze_events.extend(external_raw_events)

    written_parquet_path: str | None = None
    if parquet_output_dir and bronze_events:
        os.makedirs(parquet_output_dir, exist_ok=True)
        partition_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        out_file = os.path.join(parquet_output_dir, f"bronze_{partition_date}.parquet")
        df_bronze = pd.DataFrame(bronze_events)
        try:
            df_bronze.to_parquet(out_file, index=False)
            written_parquet_path = out_file
        except ImportError:
            jsonl_fallback = os.path.join(parquet_output_dir, f"bronze_{partition_date}.jsonl")
            df_bronze.to_json(jsonl_fallback, orient="records", lines=True)
            written_parquet_path = jsonl_fallback

    return {
        "layer": "bronze",
        "aw_online": sync_res.online,
        "discovered_buckets": sync_res.discovered_buckets,
        "raw_event_count": len(bronze_events),
        "events": bronze_events,
        "cursor_state": sync_res.cursor_state,
        "storage_target": written_parquet_path or DEFAULT_BRONZE_BUCKET,
    }


def transform_silver_clean_and_fuse(
    bronze_payload: dict[str, Any],
    local_tz_name: str = DEFAULT_LOCAL_TZ,
    max_passive_window_sec: float = 1800.0,
    session_gap_threshold_sec: float = 300.0,
    classifier_fn: Callable[[dict[str, Any]], str] | None = None,
) -> dict[str, Any]:
    """Silver Stage: Clean AFK, normalize timezones, classify, and fuse across devices."""
    raw_events: list[dict[str, Any]] = list(bronze_payload.get("events") or [])

    cleaner = SmartAFKCleaner(
        local_tz_name=local_tz_name,
        max_passive_window_sec=max_passive_window_sec,
    )
    cleaning_report = cleaner.clean_events(raw_events)

    cleaned_events = cleaning_report.cleaned_events
    if classifier_fn is not None:
        for ev in cleaned_events:
            ev["category"] = classifier_fn(ev)

    merger = CrossDeviceIntervalMerger(session_gap_threshold_sec=session_gap_threshold_sec)
    fusion_result = merger.fuse_events(cleaned_events)

    return {
        "layer": "silver",
        "raw_input_count": cleaning_report.raw_input_count,
        "dropped_invalid_count": cleaning_report.dropped_invalid_count,
        "deduplicated_count": cleaning_report.deduplicated_count,
        "total_subtracted_afk_sec": cleaning_report.total_subtracted_afk_sec,
        "total_passive_preserved_sec": cleaning_report.total_passive_preserved_sec,
        "wall_clock_active_sec": fusion_result.wall_clock_active_sec,
        "cross_device_overlap_sec": fusion_result.cross_device_overlap_sec,
        "multitasking_overlap_sec": fusion_result.multitasking_overlap_sec,
        "cleaned_events": cleaned_events,
        "timeline_segments": fusion_result.timeline_segments,
        "focus_sessions": fusion_result.focus_sessions,
        "storage_target": DEFAULT_SILVER_BUCKET,
    }


def aggregate_gold_metrics(
    silver_payload: dict[str, Any],
    local_tz_name: str = DEFAULT_LOCAL_TZ,
) -> dict[str, Any]:
    """Gold Stage: Aggregate Silver timeline & sessions into daily and weekly metrics."""
    local_tz = ZoneInfo(local_tz_name)
    segments: list[dict[str, Any]] = list(silver_payload.get("timeline_segments") or [])
    sessions: list[dict[str, Any]] = list(silver_payload.get("focus_sessions") or [])

    daily_acc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "wall_clock_active_sec": 0.0,
            "study_sec": 0.0,
            "coding_sec": 0.0,
            "productivity_sec": 0.0,
            "social_media_sec": 0.0,
            "entertainment_sec": 0.0,
            "cross_device_overlap_sec": 0.0,
            "multitasking_overlap_sec": 0.0,
            "focus_session_count": 0,
            "longest_focus_session_sec": 0.0,
            "total_focus_session_sec": 0.0,
            "interruption_count": 0,
        }
    )

    for seg in segments:
        local_date = parse_iso_utc(seg["start_ts"]).astimezone(local_tz).strftime("%Y-%m-%d")
        dur = float(seg["duration_sec"])
        cat = str(seg.get("category") or "Other")
        sec_cat = str(seg.get("secondary_category") or "")

        bucket = daily_acc[local_date]
        bucket["wall_clock_active_sec"] += dur
        if cat == "Education":
            bucket["study_sec"] += dur
        elif cat == "Coding":
            bucket["coding_sec"] += dur
        elif cat == "Productivity":
            bucket["productivity_sec"] += dur
        elif cat == "Social Media":
            bucket["social_media_sec"] += dur
        elif cat == "Entertainment":
            bucket["entertainment_sec"] += dur

        if seg.get("is_cross_device_overlap"):
            bucket["cross_device_overlap_sec"] += dur
            if sec_cat == "Social Media" and cat != "Social Media":
                bucket["social_media_sec"] += dur
            elif sec_cat == "Entertainment" and cat != "Entertainment":
                bucket["entertainment_sec"] += dur

        if seg.get("is_multitasking_overlap"):
            bucket["multitasking_overlap_sec"] += dur

    for sess in sessions:
        local_date = parse_iso_utc(sess["start_ts"]).astimezone(local_tz).strftime("%Y-%m-%d")
        net_sec = float(sess["net_focus_sec"])
        bucket = daily_acc[local_date]
        bucket["focus_session_count"] += 1
        bucket["total_focus_session_sec"] += net_sec
        bucket["longest_focus_session_sec"] = max(bucket["longest_focus_session_sec"], net_sec)
        bucket["interruption_count"] += int(sess.get("interruption_count", 0))

    daily_metrics: list[dict[str, Any]] = []
    weekly_acc: dict[str, dict[str, float]] = defaultdict(
        lambda: {
            "active_days": 0.0,
            "wall_clock_active_sec": 0.0,
            "study_and_coding_sec": 0.0,
            "social_media_sec": 0.0,
            "multitasking_overlap_sec": 0.0,
        }
    )

    for metric_date in sorted(daily_acc.keys()):
        vals = daily_acc[metric_date]
        sess_cnt = int(vals["focus_session_count"])
        avg_sess = vals["total_focus_session_sec"] / sess_cnt if sess_cnt > 0 else 0.0
        row = {
            "metric_date": metric_date,
            "wall_clock_active_sec": round(vals["wall_clock_active_sec"], 3),
            "study_sec": round(vals["study_sec"], 3),
            "coding_sec": round(vals["coding_sec"], 3),
            "productivity_sec": round(vals["productivity_sec"], 3),
            "social_media_sec": round(vals["social_media_sec"], 3),
            "entertainment_sec": round(vals["entertainment_sec"], 3),
            "cross_device_overlap_sec": round(vals["cross_device_overlap_sec"], 3),
            "multitasking_overlap_sec": round(vals["multitasking_overlap_sec"], 3),
            "focus_session_count": sess_cnt,
            "avg_focus_session_sec": round(avg_sess, 3),
            "longest_focus_session_sec": round(vals["longest_focus_session_sec"], 3),
            "interruption_count": int(vals["interruption_count"]),
        }
        daily_metrics.append(row)

        dt_obj = datetime.strptime(metric_date, "%Y-%m-%d")
        iso_year, iso_week, _ = dt_obj.isocalendar()
        week_key = f"{iso_year}-W{iso_week:02d}"
        w_bucket = weekly_acc[week_key]
        w_bucket["active_days"] += 1.0
        w_bucket["wall_clock_active_sec"] += row["wall_clock_active_sec"]
        w_bucket["study_and_coding_sec"] += row["study_sec"] + row["coding_sec"]
        w_bucket["social_media_sec"] += row["social_media_sec"]
        w_bucket["multitasking_overlap_sec"] += row["multitasking_overlap_sec"]

    weekly_metrics = [
        {
            "iso_week": wk,
            "active_days": int(w_vals["active_days"]),
            "wall_clock_active_sec": round(w_vals["wall_clock_active_sec"], 3),
            "study_and_coding_sec": round(w_vals["study_and_coding_sec"], 3),
            "social_media_sec": round(w_vals["social_media_sec"], 3),
            "multitasking_overlap_sec": round(w_vals["multitasking_overlap_sec"], 3),
        }
        for wk, w_vals in sorted(weekly_acc.items())
    ]

    return {
        "layer": "gold",
        "daily_metrics": daily_metrics,
        "weekly_metrics": weekly_metrics,
    }


def run_medallion_pipeline_once(
    external_raw_events: list[dict[str, Any]] | None = None,
    aw_base_url: str | None = None,
    local_tz_name: str = DEFAULT_LOCAL_TZ,
) -> dict[str, Any]:
    """Execute Bronze -> Silver -> Gold pipeline synchronously in memory."""
    bronze = extract_bronze_raw(
        aw_base_url=aw_base_url,
        external_raw_events=external_raw_events,
    )
    silver = transform_silver_clean_and_fuse(bronze, local_tz_name=local_tz_name)
    gold = aggregate_gold_metrics(silver, local_tz_name=local_tz_name)
    return {
        "dag_id": DAG_ID,
        "bronze": bronze,
        "silver": silver,
        "gold": gold,
    }


# ---------------------------------------------------------------------------
# Apache Airflow DAG Registration (with clean local fallback if Airflow absent)
# ---------------------------------------------------------------------------
DEFAULT_DAG_ARGS: dict[str, Any] = {
    "owner": "hung-data-engineering",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=20),
}

try:
    from airflow import DAG  # type: ignore[import-not-found]
    from airflow.operators.python import PythonOperator  # type: ignore[import-not-found]

    with DAG(
        dag_id=DAG_ID,
        description="LifeAnalytics Medallion Pipeline: Bronze (MinIO) -> Silver (Clean & Fuse) -> Gold (Metrics)",
        default_args=DEFAULT_DAG_ARGS,
        schedule="0 * * * *",
        start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
        catchup=False,
        max_active_runs=1,
        tags=["life-analytics", "medallion", "data-engineering"],
    ) as dag:

        def _airflow_bronze_task(**context: Any) -> dict[str, Any]:
            result = extract_bronze_raw()
            context["ti"].xcom_push(key="bronze_payload", value=result)
            return {"raw_event_count": result["raw_event_count"], "aw_online": result["aw_online"]}

        def _airflow_silver_task(**context: Any) -> dict[str, Any]:
            bronze_payload = context["ti"].xcom_pull(
                task_ids="bronze_ingest_raw", key="bronze_payload"
            )
            silver_res = transform_silver_clean_and_fuse(bronze_payload or {})
            context["ti"].xcom_push(key="silver_payload", value=silver_res)
            return {
                "wall_clock_active_sec": silver_res["wall_clock_active_sec"],
                "multitasking_overlap_sec": silver_res["multitasking_overlap_sec"],
            }

        def _airflow_gold_task(**context: Any) -> dict[str, Any]:
            silver_payload = context["ti"].xcom_pull(
                task_ids="silver_clean_fuse_classify", key="silver_payload"
            )
            gold_res = aggregate_gold_metrics(silver_payload or {})
            return {
                "daily_rows": len(gold_res["daily_metrics"]),
                "weekly_rows": len(gold_res["weekly_metrics"]),
            }

        bronze_task = PythonOperator(
            task_id="bronze_ingest_raw",
            python_callable=_airflow_bronze_task,
        )
        silver_task = PythonOperator(
            task_id="silver_clean_fuse_classify",
            python_callable=_airflow_silver_task,
        )
        gold_task = PythonOperator(
            task_id="gold_aggregate_metrics",
            python_callable=_airflow_gold_task,
        )

        bronze_task >> silver_task >> gold_task

except ImportError:
    dag = None
