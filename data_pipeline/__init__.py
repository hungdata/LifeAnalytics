"""LifeAnalytics Pure-Web Data Pipeline (Bronze -> Silver -> Gold)."""

from data_pipeline.cleaning.afk_cleaner import clean_web_events, subtract_idle_intervals
from data_pipeline.collector.web_sources_client import (
    fetch_github_coding_events,
    normalize_web_focus_session,
    parse_calendar_ics,
    parse_study_csv,
)
from data_pipeline.fusion.interval_merger import (
    build_focus_sessions,
    merge_web_intervals,
)

__all__ = [
    "fetch_github_coding_events",
    "parse_calendar_ics",
    "parse_study_csv",
    "normalize_web_focus_session",
    "clean_web_events",
    "subtract_idle_intervals",
    "merge_web_intervals",
    "build_focus_sessions",
]
