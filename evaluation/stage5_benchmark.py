"""
Stage 5 Quantitative Evaluation & Ablation Study Runner (`evaluation/stage5_benchmark.py`).

Measures:
1. 5-level RescueTime classifier Precision / Recall / Macro-F1 on labeled samples.
2. Pipeline Ablation Study: Raw vs. AFK-cleaned vs. Sweep-Line Union, plus
   hour-boundary splitting error vs. naive start-hour bucketing.
3. Focus Shield A/B Behavioral Comparison (mean session length, distraction shifts/hr,
   Productivity Pulse, and Focus Score).

Run via CLI:
    python -m evaluation.stage5_benchmark
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data_pipeline.cleaning.afk_cleaner import clean_web_events
from data_pipeline.fusion.interval_merger import merge_web_intervals
from ml_engine.analytics.behavioral_analytics import (
    aggregate_hourly_buckets_for_date,
    compute_real_avg_session_min,
)
from ml_engine.openai_service import classify_rescuetime_activity
from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse

LABELED_ACTIVITY_BENCHMARK: list[dict[str, Any]] = [
    # +2 Very Productive (Coding / Education)
    {"app_name": "Visual Studio Code", "domain": "", "title": "main.py — LifeAnalytics", "expected_level": 2},
    {"app_name": "Cursor", "domain": "", "title": "behavioral_analytics.py", "expected_level": 2},
    {"app_name": "Terminal", "domain": "", "title": "pytest -v backend/tests", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "github.com", "title": "hungdata/LifeAnalytics Pull Request", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "leetcode.com", "title": "Two Sum - LeetCode", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "coursera.org", "title": "Machine Learning Specialization Week 2", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "arxiv.org", "title": "Attention Is All You Need PDF", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "youtube.com", "title": "MIT 6.006 Algorithms Lecture 1", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "youtube.com", "title": "Hướng dẫn FastAPI & PostgreSQL Python", "expected_level": 2},
    {"app_name": "Google Chrome", "domain": "docs.python.org", "title": "datetime — Basic date and time types", "expected_level": 2},
    # +1 Productive
    {"app_name": "Notion", "domain": "notion.so", "title": "Sprint Planning & Research Notes", "expected_level": 1},
    {"app_name": "Google Chrome", "domain": "docs.google.com", "title": "Báo cáo Giai đoạn 5 LifeAnalytics", "expected_level": 1},
    {"app_name": "Google Chrome", "domain": "chatgpt.com", "title": "Review SQL query optimization", "expected_level": 1},
    {"app_name": "Google Chrome", "domain": "localhost:8501", "title": "LifeAnalytics Dashboard", "expected_level": 1},
    {"app_name": "Google Chrome", "domain": "google.com", "title": "facebook - Google Search", "expected_level": 1},
    {"app_name": "Preview", "domain": "", "title": "Weekly Schedule", "expected_level": 1},
    # 0 Neutral
    {"app_name": "Finder", "domain": "", "title": "Downloads", "expected_level": 0},
    {"app_name": "System Settings", "domain": "", "title": "Privacy & Security", "expected_level": 0},
    {"app_name": "Google Chrome", "domain": "", "title": "New Tab", "expected_level": 0},
    {"app_name": "Microsoft Edge", "domain": "newtab", "title": "Tab mới", "expected_level": 0},
    {"app_name": "Explorer", "domain": "", "title": "Projects", "expected_level": 0},
    # -1 Distracting / Communication / Personal
    {"app_name": "Zalo", "domain": "chat.zalo.me", "title": "Zalo Web", "expected_level": -1},
    {"app_name": "Google Chrome", "domain": "messenger.com", "title": "Messenger", "expected_level": -1},
    {"app_name": "Discord", "domain": "discord.com", "title": "General Voice Channel", "expected_level": -1},
    {"app_name": "Google Chrome", "domain": "vnexpress.net", "title": "Tin tức thời sự 24h", "expected_level": -1},
    {"app_name": "Google Chrome", "domain": "shopee.vn", "title": "Flash Sale 12.12", "expected_level": -1},
    # -2 Very Distracting (Social Media / Entertainment / Games)
    {"app_name": "Google Chrome", "domain": "facebook.com", "title": "Facebook", "expected_level": -2},
    {"app_name": "Google Chrome", "domain": "tiktok.com", "title": "For You - TikTok", "expected_level": -2},
    {"app_name": "Google Chrome", "domain": "instagram.com", "title": "Instagram Reels", "expected_level": -2},
    {"app_name": "Google Chrome", "domain": "youtube.com", "title": "Funny Cats Compilation #shorts", "expected_level": -2},
    {"app_name": "Google Chrome", "domain": "netflix.com", "title": "Watch Series Online", "expected_level": -2},
    {"app_name": "Chess", "domain": "", "title": "Game 1", "app_category": "public.app-category.board-games", "expected_level": -2},
]


def evaluate_classifier(samples: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Evaluate 5-level RescueTime classifier accuracy, macro Precision/Recall/F1."""
    dataset = samples or LABELED_ACTIVITY_BENCHMARK
    levels = (-2, -1, 0, 1, 2)
    tp: dict[int, int] = defaultdict(int)
    fp: dict[int, int] = defaultdict(int)
    fn: dict[int, int] = defaultdict(int)
    misclassified: list[dict[str, Any]] = []

    correct = 0
    for row in dataset:
        pred = classify_rescuetime_activity(
            app_name=str(row.get("app_name", "")),
            domain=str(row.get("domain", "")),
            title=str(row.get("title", "")),
            app_category=str(row.get("app_category", "")),
        )
        y_true = int(row["expected_level"])
        y_pred = int(pred["productivity_level"])
        if y_true == y_pred:
            correct += 1
            tp[y_true] += 1
        else:
            fp[y_pred] += 1
            fn[y_true] += 1
            misclassified.append(
                {
                    "title": row.get("title"),
                    "domain": row.get("domain"),
                    "expected_level": y_true,
                    "predicted_level": y_pred,
                    "category": pred["category"],
                }
            )

    per_level: dict[str, dict[str, float]] = {}
    precisions: list[float] = []
    recalls: list[float] = []
    f1s: list[float] = []

    for lvl in levels:
        support = tp[lvl] + fn[lvl]
        if support == 0 and fp[lvl] == 0:
            continue
        prec = tp[lvl] / (tp[lvl] + fp[lvl]) if (tp[lvl] + fp[lvl]) > 0 else 0.0
        rec = tp[lvl] / support if support > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        precisions.append(prec)
        recalls.append(rec)
        f1s.append(f1)
        per_level[str(lvl)] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": float(support),
        }

    total = max(1, len(dataset))
    return {
        "total_samples": len(dataset),
        "accuracy": round(correct / total, 4),
        "macro_precision": round(sum(precisions) / max(1, len(precisions)), 4),
        "macro_recall": round(sum(recalls) / max(1, len(recalls)), 4),
        "macro_f1": round(sum(f1s) / max(1, len(f1s)), 4),
        "per_level": per_level,
        "misclassified": misclassified,
    }


def evaluate_pipeline_ablation() -> dict[str, Any]:
    """
    Measure time-accounting distortion before vs. after AFK cleaning,
    Sweep-Line interval fusion, and hour-boundary splitting.
    """
    raw_events = [
        # 60m Focus Room session with 15m tab hidden (not passive) -> 45m effective
        {
            "event_uid": "ab_1",
            "source": "web_focus_room",
            "category": "Coding",
            "title": "Implement FastAPI endpoints",
            "start_ts": "2026-12-20T02:00:00Z",  # 09:00 local
            "end_ts": "2026-12-20T03:00:00Z",    # 10:00 local
            "duration_sec": 3600.0,
            "hidden_duration_sec": 900.0,
            "is_passive_reading": False,
        },
        # Overlapping 25m GitHub push event inside 09:20-09:45 local
        {
            "event_uid": "ab_2",
            "source": "github_web",
            "category": "Coding",
            "title": "GitHub Push: hungdata/LifeAnalytics",
            "start_ts": "2026-12-20T02:20:00Z",
            "end_ts": "2026-12-20T02:45:00Z",
            "duration_sec": 1500.0,
            "hidden_duration_sec": 0.0,
        },
        # 20m Passive PDF reading (tab hidden for 10m while reading textbook -> preserved!)
        {
            "event_uid": "ab_3",
            "source": "web_focus_room",
            "category": "Education",
            "title": "Algorithm Design PDF",
            "start_ts": "2026-12-20T03:10:00Z",  # 10:10 local
            "end_ts": "2026-12-20T03:30:00Z",    # 10:30 local
            "duration_sec": 1200.0,
            "hidden_duration_sec": 600.0,
            "is_passive_reading": True,
        },
    ]

    raw_wall_sec = sum(float(e["duration_sec"]) for e in raw_events)
    cleaned = clean_web_events(raw_events, tz_name="Asia/Ho_Chi_Minh")
    cleaned_sec = sum(float(e["duration_sec"]) for e in cleaned)
    fused = merge_web_intervals(cleaned)
    union_sec = float(fused["total_union_sec"])

    # Hour-boundary splitting test on 90m cross-hour Deep Work (09:50 -> 11:20 local)
    cross_hour_event = [
        {
            "start_time": "2026-12-20T09:50:00+07:00",
            "end_time": "2026-12-20T11:20:00+07:00",
            "duration_sec": 5400.0,
            "productivity_level": 2,
            "category": "Coding",
        }
    ]
    split_buckets = aggregate_hourly_buckets_for_date(
        cross_hour_event,
        target_date=date(2026, 12, 20),
        tz_name="Asia/Ho_Chi_Minh",
    )
    hmap = {b["hour"]: b["focus_min"] for b in split_buckets}
    naive_h9_min = 90.0
    naive_overflow_min = max(0.0, naive_h9_min - 60.0)

    return {
        "raw_total_min": round(raw_wall_sec / 60.0, 2),
        "after_afk_clean_min": round(cleaned_sec / 60.0, 2),
        "after_sweepline_union_min": round(union_sec / 60.0, 2),
        "overlap_prevented_min": round(float(fused["overlap_sec"]) / 60.0, 2),
        "overcount_reduction_pct": round(((raw_wall_sec - union_sec) / raw_wall_sec) * 100.0, 2),
        "cross_hour_split_min": {"09h": hmap[9], "10h": hmap[10], "11h": hmap[11]},
        "naive_start_hour_overflow_min": naive_overflow_min,
        "split_hour_overflow_min": max(0.0, max(hmap[9], hmap[10], hmap[11]) - 60.0),
    }


def _summarize_condition(events: list[dict[str, Any]], goal_hours: float = 4.0) -> dict[str, Any]:
    pulse = calculate_productivity_pulse(events)
    avg_info = compute_real_avg_session_min(events)
    switches = sum(int(e.get("tab_switches", 0)) for e in events)
    dist_shifts = sum(
        1
        for i in range(1, len(events))
        if int(events[i - 1].get("productivity_level", 0)) > 0 and int(events[i].get("productivity_level", 0)) < 0
    )
    active_h = max(pulse["total_active_sec"] / 3600.0, 0.25)
    focus_h = pulse["focus_work_sec"] / 3600.0
    fscore = calculate_focus_score(
        study_hours=focus_h,
        study_goal_hours=goal_hours,
        avg_session_min=avg_info["avg_session_min"],
        social_media_hours=pulse["distracting_sec"] / 3600.0,
        tab_switches=switches,
        completed_goals=1 if focus_h >= goal_hours else 0,
        total_goals=1,
    )
    return {
        "focus_hours": round(focus_h, 2),
        "avg_session_min": avg_info["avg_session_min"],
        "longest_session_min": avg_info["longest_session_min"],
        "distraction_shifts_per_hour": round(dist_shifts / active_h, 2),
        "productivity_pulse": pulse["pulse_score"],
        "focus_score": fscore.total_score,
    }


def evaluate_ab_shield_sessions(
    baseline_events: list[dict[str, Any]] | None = None,
    shield_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare Baseline (Shield Off) vs. Hyper Focus Shield On across behavioral KPIs."""
    base = baseline_events or [
        {"duration_sec": 720, "productivity_level": 2, "tab_switches": 4},
        {"duration_sec": 600, "productivity_level": -2, "tab_switches": 3},
        {"duration_sec": 900, "productivity_level": 2, "tab_switches": 5},
        {"duration_sec": 480, "productivity_level": -1, "tab_switches": 2},
        {"duration_sec": 840, "productivity_level": 1, "tab_switches": 4},
        {"duration_sec": 540, "productivity_level": -2, "tab_switches": 3},
    ]
    shield = shield_events or [
        {"duration_sec": 2400, "productivity_level": 2, "tab_switches": 2},
        {"duration_sec": 180, "productivity_level": 0, "tab_switches": 1},
        {"duration_sec": 2700, "productivity_level": 2, "tab_switches": 1},
        {"duration_sec": 300, "productivity_level": -1, "tab_switches": 1},
        {"duration_sec": 2100, "productivity_level": 1, "tab_switches": 1},
    ]
    base_res = _summarize_condition(base)
    shield_res = _summarize_condition(shield)
    return {
        "baseline_no_shield": base_res,
        "hyper_focus_shield": shield_res,
        "delta": {
            "avg_session_min_diff": round(shield_res["avg_session_min"] - base_res["avg_session_min"], 2),
            "distraction_shifts_hr_diff": round(
                shield_res["distraction_shifts_per_hour"] - base_res["distraction_shifts_per_hour"], 2
            ),
            "pulse_diff": round(shield_res["productivity_pulse"] - base_res["productivity_pulse"], 1),
            "focus_score_diff": round(shield_res["focus_score"] - base_res["focus_score"], 1),
        },
    }


def run_full_stage5_benchmark(export_json_path: str | None = None) -> dict[str, Any]:
    """Execute all 3 Stage 5 evaluation suites and return a JSON-serializable summary."""
    clf_res = evaluate_classifier()
    ablation_res = evaluate_pipeline_ablation()
    ab_res = evaluate_ab_shield_sessions()
    result: dict[str, Any] = {
        "classifier_benchmark": clf_res,
        "pipeline_ablation": ablation_res,
        "shield_ab_comparison": ab_res,
    }
    if export_json_path:
        raw = json.loads(Path(export_json_path).read_text(encoding="utf-8"))
        events = raw.get("events", []) if isinstance(raw, dict) else []
        if events:
            tz = ZoneInfo("Asia/Ho_Chi_Minh")
            result["exported_log_summary"] = {
                "event_count": len(events),
                "condition_metrics": _summarize_condition(events),
                "timezone": tz.key,
            }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="LifeAnalytics Stage 5 Quantitative Evaluation & Ablation")
    parser.add_argument("--export-json", default="", help="Optional path to /api/v1/privacy/export JSON log")
    args = parser.parse_args()
    report = run_full_stage5_benchmark(export_json_path=args.export_json or None)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
