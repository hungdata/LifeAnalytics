"""
Pure-Web Data Collectors for LifeAnalytics (Zero Desktop/Mobile App Installation).

Supported 100% Web & Cloud Data Sources:
1. GitHub Public Events REST API (`https://api.github.com/users/{username}/events/public`)
2. Browser Focus Room Telemetry (`Page Visibility API` & `blur`/`focus` session payloads)
3. Google Calendar / iCal `.ics` Web Uploads
4. Structured Study Log `.csv` Web Uploads
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import requests

DEFAULT_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

CODING_EVENT_MINUTES: dict[str, int] = {
    "PushEvent": 25,
    "PullRequestEvent": 30,
    "PullRequestReviewEvent": 20,
    "CreateEvent": 15,
    "IssuesEvent": 15,
}


def _make_idempotency_key(source: str, start_iso: str, end_iso: str, title: str) -> str:
    digest = hashlib.sha256(f"{source}|{start_iso}|{end_iso}|{title}".encode("utf-8")).hexdigest()
    return digest[:32]


def _parse_iso_utc(raw_ts: str) -> datetime:
    cleaned = raw_ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=DEFAULT_TZ)
    return dt.astimezone(timezone.utc)


def fetch_github_coding_events(
    username: str,
    max_pages: int = 2,
    timeout_sec: float = 6.0,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    """
    Query real GitHub REST API `/users/{username}/events/public` and convert
    real developer activity into normalized Coding intervals.
    Returns an empty list on network failure, rate-limit, or unknown username (zero mock data).
    """
    clean_user = (username or "").strip().lstrip("@")
    if not clean_user:
        return []

    http = session or requests.Session()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "LifeAnalytics-PureWeb/2.0",
    }
    normalized: list[dict[str, Any]] = []

    for page in range(1, max(1, max_pages) + 1):
        url = f"https://api.github.com/users/{clean_user}/events/public"
        try:
            resp = http.get(
                url,
                params={"per_page": 50, "page": page},
                headers=headers,
                timeout=timeout_sec,
            )
            if resp.status_code != 200:
                break
            payload = resp.json()
            if not isinstance(payload, list) or not payload:
                break
        except (requests.RequestException, ValueError):
            break

        for item in payload:
            ev_type = str(item.get("type") or "")
            if ev_type not in CODING_EVENT_MINUTES:
                continue
            created_raw = item.get("created_at")
            if not created_raw:
                continue
            try:
                end_utc = _parse_iso_utc(str(created_raw))
            except ValueError:
                continue

            commits = item.get("payload", {}).get("commits") or []
            est_minutes = CODING_EVENT_MINUTES[ev_type] + min(len(commits) * 5, 25)
            start_utc = end_utc - timedelta(minutes=est_minutes)
            repo_name = str(item.get("repo", {}).get("name") or "github-repo")
            title = f"GitHub {ev_type.replace('Event', '')}: {repo_name}"
            ev_id = str(item.get("id") or _make_idempotency_key("github_web", start_utc.isoformat(), end_utc.isoformat(), title))

            normalized.append(
                {
                    "event_uid": f"gh_{ev_id}",
                    "idempotency_key": _make_idempotency_key(
                        "github_web", start_utc.isoformat(), end_utc.isoformat(), title
                    ),
                    "source": "github_web",
                    "start_ts": start_utc.isoformat(),
                    "end_ts": end_utc.isoformat(),
                    "duration_sec": float(est_minutes * 60),
                    "hidden_duration_sec": 0.0,
                    "tab_switches": 0,
                    "category": "Coding",
                    "title": title,
                    "url": f"https://github.com/{repo_name}",
                    "is_passive_reading": False,
                }
            )

    normalized.sort(key=lambda r: r["start_ts"])
    return normalized


def _parse_ics_datetime(raw_val: str) -> datetime:
    val = raw_val.strip()
    if ":" in val:
        val = val.split(":", 1)[1].strip()
    if val.endswith("Z"):
        return datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    if "T" in val:
        return datetime.strptime(val[:15], "%Y%m%dT%H%M%S").replace(tzinfo=DEFAULT_TZ).astimezone(timezone.utc)
    return datetime.strptime(val[:8], "%Y%m%d").replace(tzinfo=DEFAULT_TZ).astimezone(timezone.utc)


def parse_calendar_ics(ics_text: str) -> list[dict[str, Any]]:
    """Parse real Google Calendar / iCal `.ics` text into normalized Web events."""
    if not ics_text or "BEGIN:VEVENT" not in ics_text:
        return []

    unfolded = ics_text.replace("\r\n ", "").replace("\n ", "")
    blocks = unfolded.split("BEGIN:VEVENT")[1:]
    events: list[dict[str, Any]] = []

    for block in blocks:
        body = block.split("END:VEVENT")[0]
        fields: dict[str, str] = {}
        for line in body.splitlines():
            line = line.strip()
            if not line or ":" not in line:
                continue
            key_part = line.split(":", 1)[0].split(";", 1)[0].upper()
            fields[key_part] = line

        if "DTSTART" not in fields or "DTEND" not in fields:
            continue
        try:
            start_utc = _parse_ics_datetime(fields["DTSTART"])
            end_utc = _parse_ics_datetime(fields["DTEND"])
        except ValueError:
            continue

        dur_sec = (end_utc - start_utc).total_seconds()
        if dur_sec <= 0 or dur_sec > 86400:
            continue

        summary = fields.get("SUMMARY", "SUMMARY:Study Event").split(":", 1)[1].strip() or "Study Event"
        uid = fields.get("UID", "").split(":", 1)[-1].strip()
        idem = _make_idempotency_key("calendar_ics", start_utc.isoformat(), end_utc.isoformat(), summary)

        events.append(
            {
                "event_uid": uid or f"ics_{idem[:16]}",
                "idempotency_key": idem,
                "source": "calendar_ics",
                "start_ts": start_utc.isoformat(),
                "end_ts": end_utc.isoformat(),
                "duration_sec": float(dur_sec),
                "hidden_duration_sec": 0.0,
                "tab_switches": 0,
                "category": "Education",
                "title": summary,
                "url": "",
                "is_passive_reading": False,
            }
        )

    events.sort(key=lambda r: r["start_ts"])
    return events


def parse_study_csv(csv_text: str) -> list[dict[str, Any]]:
    """
    Parse uploaded `.csv` study logs into normalized Web events.
    Expected columns: `title` (or `task_title`), `start_ts`, and `duration_min` (or `duration_sec`),
    with optional `category` and `tab_switches`.
    """
    if not csv_text or not csv_text.strip():
        return []

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    results: list[dict[str, Any]] = []

    for row in reader:
        if not row:
            continue
        title = (row.get("title") or row.get("task_title") or "").strip()
        raw_start = (row.get("start_ts") or row.get("timestamp") or "").strip()
        if not title or not raw_start:
            continue
        try:
            start_utc = _parse_iso_utc(raw_start)
            if row.get("duration_sec"):
                dur_sec = float(row["duration_sec"])
            else:
                dur_sec = float(row.get("duration_min") or 0.0) * 60.0
        except (ValueError, TypeError):
            continue

        if dur_sec <= 0:
            continue
        end_utc = start_utc + timedelta(seconds=dur_sec)
        category = (row.get("category") or "Education").strip() or "Education"
        tab_switches = max(0, int(float(row.get("tab_switches") or 0)))
        idem = _make_idempotency_key("csv_upload", start_utc.isoformat(), end_utc.isoformat(), title)

        results.append(
            {
                "event_uid": f"csv_{idem[:16]}",
                "idempotency_key": idem,
                "source": "csv_upload",
                "start_ts": start_utc.isoformat(),
                "end_ts": end_utc.isoformat(),
                "duration_sec": dur_sec,
                "hidden_duration_sec": 0.0,
                "tab_switches": tab_switches,
                "category": category,
                "title": title,
                "url": (row.get("url") or "").strip(),
                "is_passive_reading": False,
            }
        )

    results.sort(key=lambda r: r["start_ts"])
    return results


def normalize_web_focus_session(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize a browser Focus Room session emitted via Page Visibility API."""
    title = str(payload.get("task_title") or payload.get("title") or "Phiên tự học trên Web").strip()
    category = str(payload.get("category") or "Education").strip()
    active_sec = max(0.0, float(payload.get("active_duration_sec") or payload.get("duration_sec") or 0.0))
    hidden_sec = max(0.0, float(payload.get("hidden_duration_sec") or 0.0))
    tab_switches = max(0, int(payload.get("tab_switches") or 0))
    is_passive = bool(payload.get("is_passive_reading", False))

    now_utc = datetime.now(timezone.utc)
    if payload.get("end_ts"):
        end_utc = _parse_iso_utc(str(payload["end_ts"]))
    else:
        end_utc = now_utc

    total_wall_sec = active_sec + hidden_sec
    if payload.get("start_ts"):
        start_utc = _parse_iso_utc(str(payload["start_ts"]))
        if total_wall_sec <= 0:
            total_wall_sec = max(0.0, (end_utc - start_utc).total_seconds())
    else:
        start_utc = end_utc - timedelta(seconds=max(total_wall_sec, active_sec))

    idem = _make_idempotency_key("web_focus_room", start_utc.isoformat(), end_utc.isoformat(), title)
    return {
        "event_uid": str(payload.get("event_uid") or f"web_{idem[:16]}"),
        "idempotency_key": str(payload.get("idempotency_key") or idem),
        "source": "web_focus_room",
        "start_ts": start_utc.isoformat(),
        "end_ts": end_utc.isoformat(),
        "duration_sec": float(max(total_wall_sec, active_sec)),
        "active_duration_sec": float(active_sec),
        "hidden_duration_sec": float(hidden_sec),
        "tab_switches": tab_switches,
        "category": category,
        "title": title,
        "url": str(payload.get("url") or ""),
        "is_passive_reading": is_passive,
    }
