"""
Apache Airflow Medallion DAG Blueprint for LifeAnalytics (100% Pure Web Edition).

Orchestrates:
- Bronze Layer: Raw Web Focus Room payloads, GitHub REST API events, Calendar `.ics` in S3/MinIO
- Silver Layer: Browser Tab-Blur/Idle subtraction, $O(N \\log N)$ cross-source union, Hybrid Rule + OpenAI classification
- Gold Layer: Daily & Weekly behavioral metrics + Focus Score in Cloud PostgreSQL (Supabase / Neon)
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from data_pipeline.cleaning.afk_cleaner import clean_web_events
from data_pipeline.fusion.interval_merger import build_focus_sessions, merge_web_intervals

DAG_CONFIG: dict[str, Any] = {
    "dag_id": "lifeanalytics_pure_web_medallion_v2",
    "schedule_interval": "0 * * * *",
    "catchup": False,
    "default_args": {
        "owner": "hung-web-data-lead",
        "retries": 2,
        "retry_delay_minutes": 5,
    },
}


def run_silver_transformation(raw_web_events: list[dict[str, Any]]) -> dict[str, Any]:
    """Execute Silver-stage cleaning, cross-source interval fusion, and sessionization."""
    cleaned = clean_web_events(raw_web_events)
    fused = merge_web_intervals(cleaned)
    focus_sessions = build_focus_sessions(cleaned)
    return {
        "cleaned_events": cleaned,
        "fusion_summary": fused,
        "focus_sessions": focus_sessions,
        "processed_at": datetime.utcnow().isoformat() + "Z",
    }


try:
    from airflow import DAG  # type: ignore[import-not-found]
    from airflow.operators.python import PythonOperator  # type: ignore[import-not-found]

    with DAG(
        dag_id=DAG_CONFIG["dag_id"],
        start_date=datetime(2026, 1, 1),
        schedule=DAG_CONFIG["schedule_interval"],
        catchup=False,
        default_args={
            "owner": "hung-web-data-lead",
            "retries": 2,
            "retry_delay": timedelta(minutes=5),
        },
        tags=["lifeanalytics", "pure-web", "medallion", "openai"],
    ) as dag:
        silver_task = PythonOperator(
            task_id="silver_clean_and_fuse_web_events",
            python_callable=lambda: run_silver_transformation([]),
        )
except ImportError:
    dag = None
