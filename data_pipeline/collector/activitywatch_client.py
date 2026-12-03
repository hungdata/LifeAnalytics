"""Production ActivityWatch REST API Collector for LifeAnalytics.

Connects to a real local ActivityWatch server (`http://localhost:5600/api/0`)
to discover watcher buckets, fetch raw activity events using an incremental
time-window cursor (`start`, `end`), handle transient network/daemon failures
gracefully without fabricating mock data, and normalize heterogeneous watcher
payloads into canonical LifeAnalytics event dictionaries.
"""

from __future__ import annotations

import hashlib
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

DEFAULT_ACTIVITYWATCH_URL = "http://localhost:5600/api/0"

SUPPORTED_WATCHER_PREFIXES: tuple[str, ...] = (
    "aw-watcher-window",
    "aw-watcher-web",
    "aw-watcher-afk",
    "aw-watcher-vscode",
)


def parse_iso_utc(ts_value: str | datetime) -> datetime:
    """Parse an ISO-8601 timestamp or datetime object into timezone-aware UTC."""
    if isinstance(ts_value, datetime):
        if ts_value.tzinfo is None:
            return ts_value.replace(tzinfo=timezone.utc)
        return ts_value.astimezone(timezone.utc)

    cleaned = ts_value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_iso_utc(dt: datetime) -> str:
    """Format a datetime as canonical lossless UTC ISO-8601 string."""
    return dt.astimezone(timezone.utc).isoformat()


def compute_event_uid(
    source: str,
    device: str,
    start_ts: str,
    app: str,
    title: str,
    url: str | None,
    is_afk: bool,
) -> str:
    """Generate a deterministic SHA-256 UID for idempotent event ingestion."""
    canonical = (
        f"{source}|{device}|{start_ts}|{app}|"
        f"{title}|{url or ''}|{1 if is_afk else 0}"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def detect_watcher_source(bucket_id: str, bucket_meta: dict[str, Any] | None = None) -> str:
    """Map an ActivityWatch bucket ID/metadata to a canonical watcher source name."""
    client_name = str((bucket_meta or {}).get("client", "")).strip()
    for prefix in SUPPORTED_WATCHER_PREFIXES:
        if bucket_id.startswith(prefix) or client_name.startswith(prefix):
            return prefix
    bucket_type = str((bucket_meta or {}).get("type", "")).strip()
    if bucket_type == "currentwindow":
        return "aw-watcher-window"
    if bucket_type.startswith("web.tab"):
        return "aw-watcher-web"
    if bucket_type == "afkstatus":
        return "aw-watcher-afk"
    if bucket_type.startswith("app.editor"):
        return "aw-watcher-vscode"
    return client_name or bucket_id.split("_")[0]


def normalize_aw_event(
    raw_event: dict[str, Any],
    bucket_id: str,
    bucket_meta: dict[str, Any] | None = None,
    default_device: str = "desktop-local",
) -> dict[str, Any]:
    """Normalize a raw ActivityWatch JSON event into a standard LifeAnalytics dict.

    Standard schema keys:
        - `event_uid`: Deterministic SHA-256 32-char hex identifier
        - `source`: Watcher identifier (`aw-watcher-window`, `aw-watcher-web`, etc.)
        - `device`: Hostname from ActivityWatch bucket metadata
        - `start_ts`: UTC ISO-8601 start timestamp
        - `end_ts`: UTC ISO-8601 end timestamp
        - `duration_sec`: Event duration in seconds (float)
        - `app`: Application name
        - `title`: Window title, web tab title, or VS Code project/file descriptor
        - `url`: URL string if browser watcher, else None
        - `is_afk`: Boolean indicating AFK idle interval
    """
    meta = bucket_meta or {}
    source = detect_watcher_source(bucket_id, meta)
    hostname = str(meta.get("hostname") or "").strip()
    device = hostname if hostname and hostname != "unknown" else default_device

    start_dt = parse_iso_utc(raw_event["timestamp"])
    duration_sec = round(float(raw_event.get("duration", 0.0)), 3)
    end_dt = start_dt + timedelta(seconds=max(duration_sec, 0.0))

    start_ts = format_iso_utc(start_dt)
    end_ts = format_iso_utc(end_dt)

    data = raw_event.get("data") or {}
    if not isinstance(data, dict):
        data = {}

    is_afk = False
    url: str | None = None
    app = ""
    title = ""

    if source == "aw-watcher-afk":
        status = str(data.get("status", "")).strip().lower()
        is_afk = status == "afk"
        app = "system-afk"
        title = status or "unknown"
    elif source == "aw-watcher-web":
        raw_url = data.get("url")
        url = str(raw_url).strip() if raw_url else None
        app = str(data.get("browser") or meta.get("client") or "browser").strip()
        title = str(data.get("title") or "").strip()
    elif source == "aw-watcher-vscode":
        app = "VS Code"
        project = str(data.get("project") or "").strip()
        file_path = str(data.get("file") or "").strip()
        language = str(data.get("language") or "").strip()
        parts = [p for p in (project, os.path.basename(file_path) if file_path else "", language) if p]
        title = " — ".join(parts) if parts else "VS Code Session"
    else:
        app = str(data.get("app") or "").strip()
        title = str(data.get("title") or "").strip()
        raw_url = data.get("url")
        url = str(raw_url).strip() if raw_url else None

    event_uid = compute_event_uid(
        source=source,
        device=device,
        start_ts=start_ts,
        app=app,
        title=title,
        url=url,
        is_afk=is_afk,
    )

    return {
        "event_uid": event_uid,
        "source": source,
        "device": device,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "duration_sec": duration_sec,
        "app": app,
        "title": title,
        "url": url,
        "is_afk": is_afk,
    }


@dataclass
class IncrementalCursor:
    """Tracks per-bucket UTC sync watermarks for incremental ActivityWatch polling."""

    bucket_watermarks: dict[str, str] = field(default_factory=dict)
    lookback_overlap_sec: int = 60

    def get_window(
        self,
        bucket_id: str,
        now_utc: datetime | None = None,
        initial_lookback_hours: int = 24,
    ) -> tuple[datetime, datetime]:
        """Compute `(start_utc, end_utc)` query window for a specific bucket."""
        end_utc = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        last_iso = self.bucket_watermarks.get(bucket_id)
        if last_iso:
            start_utc = parse_iso_utc(last_iso) - timedelta(seconds=self.lookback_overlap_sec)
        else:
            start_utc = end_utc - timedelta(hours=initial_lookback_hours)
        if start_utc > end_utc:
            start_utc = end_utc
        return start_utc, end_utc

    def advance(self, bucket_id: str, synced_end_utc: datetime) -> None:
        """Advance the high-water mark for `bucket_id` after successful ingestion."""
        self.bucket_watermarks[bucket_id] = format_iso_utc(synced_end_utc)

    def to_dict(self) -> dict[str, Any]:
        """Serialize cursor state for persistent checkpoint storage."""
        return {
            "lookback_overlap_sec": self.lookback_overlap_sec,
            "bucket_watermarks": dict(self.bucket_watermarks),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> IncrementalCursor:
        """Restore cursor state from a persisted checkpoint dictionary."""
        return cls(
            bucket_watermarks=dict(payload.get("bucket_watermarks") or {}),
            lookback_overlap_sec=int(payload.get("lookback_overlap_sec", 60)),
        )


@dataclass
class SyncBatchResult:
    """Result container returned by incremental ActivityWatch collection runs."""

    online: bool
    base_url: str
    discovered_buckets: list[str]
    events: list[dict[str, Any]]
    cursor_state: dict[str, Any]
    error: str | None = None


class ActivityWatchClient:
    """HTTP client for querying real ActivityWatch buckets and time-windowed events."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_sec: float = 5.0,
        max_retries: int = 2,
        backoff_factor: float = 0.3,
        session: requests.Session | None = None,
    ) -> None:
        resolved_url = base_url or os.getenv("ACTIVITYWATCH_URL", DEFAULT_ACTIVITYWATCH_URL)
        self.base_url = resolved_url.rstrip("/")
        self.timeout_sec = timeout_sec
        self.session = session or self._build_retry_session(max_retries, backoff_factor)

    @staticmethod
    def _build_retry_session(max_retries: int, backoff_factor: float) -> requests.Session:
        session = requests.Session()
        retry_policy = Retry(
            total=max_retries,
            connect=max_retries,
            read=max_retries,
            backoff_factor=backoff_factor,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_policy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)
        return session

    def healthcheck(self) -> dict[str, Any]:
        """Check whether the local ActivityWatch server is reachable."""
        info_url = self.base_url.replace("/api/0", "/api/0/info")
        if not info_url.endswith("/info"):
            info_url = f"{self.base_url}/info"
        try:
            resp = self.session.get(info_url, timeout=self.timeout_sec)
            resp.raise_for_status()
            payload = resp.json() if resp.content else {}
            return {
                "online": True,
                "base_url": self.base_url,
                "hostname": payload.get("hostname"),
                "version": payload.get("version"),
                "testing": payload.get("testing", False),
                "error": None,
            }
        except requests.RequestException as exc:
            logger.warning("ActivityWatch server offline or unreachable at %s: %s", self.base_url, exc)
            return {
                "online": False,
                "base_url": self.base_url,
                "hostname": None,
                "version": None,
                "testing": None,
                "error": str(exc),
            }

    def discover_buckets(
        self,
        watcher_prefixes: tuple[str, ...] = SUPPORTED_WATCHER_PREFIXES,
        graceful_offline: bool = True,
    ) -> dict[str, dict[str, Any]]:
        """Query `/buckets/` and filter supported ActivityWatch watcher buckets."""
        url = f"{self.base_url}/buckets/"
        try:
            resp = self.session.get(url, timeout=self.timeout_sec)
            resp.raise_for_status()
            raw_buckets: dict[str, dict[str, Any]] = resp.json() or {}
        except requests.RequestException as exc:
            if not graceful_offline:
                raise
            logger.warning("Graceful offline fallback during bucket discovery (%s): %s", url, exc)
            return {}

        matched: dict[str, dict[str, Any]] = {}
        for bucket_id, meta in raw_buckets.items():
            source = detect_watcher_source(bucket_id, meta)
            if any(
                bucket_id.startswith(prefix) or source == prefix
                for prefix in watcher_prefixes
            ):
                matched[bucket_id] = meta
        return matched

    def fetch_bucket_events(
        self,
        bucket_id: str,
        start_utc: datetime | str,
        end_utc: datetime | str,
        bucket_meta: dict[str, Any] | None = None,
        limit: int = -1,
        graceful_offline: bool = True,
    ) -> list[dict[str, Any]]:
        """Fetch and normalize events for a single bucket between `start_utc` and `end_utc`."""
        start_dt = parse_iso_utc(start_utc)
        end_dt = parse_iso_utc(end_utc)
        params: dict[str, Any] = {
            "start": start_dt.isoformat(),
            "end": end_dt.isoformat(),
        }
        if limit > 0:
            params["limit"] = limit

        url = f"{self.base_url}/buckets/{bucket_id}/events"
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout_sec)
            resp.raise_for_status()
            raw_events: list[dict[str, Any]] = resp.json() or []
        except requests.RequestException as exc:
            if not graceful_offline:
                raise
            logger.warning("Graceful offline fallback fetching events from %s: %s", bucket_id, exc)
            return []

        normalized: list[dict[str, Any]] = []
        for raw_ev in raw_events:
            if "timestamp" not in raw_ev:
                continue
            normalized.append(normalize_aw_event(raw_ev, bucket_id=bucket_id, bucket_meta=bucket_meta))
        normalized.sort(key=lambda item: item["start_ts"])
        return normalized

    def sync_incremental(
        self,
        cursor: IncrementalCursor | None = None,
        now_utc: datetime | None = None,
        initial_lookback_hours: int = 24,
        watcher_prefixes: tuple[str, ...] = SUPPORTED_WATCHER_PREFIXES,
        graceful_offline: bool = True,
    ) -> SyncBatchResult:
        """Discover supported buckets and incrementally pull new events since last cursor."""
        active_cursor = cursor or IncrementalCursor()
        sync_end = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)

        try:
            buckets = self.discover_buckets(
                watcher_prefixes=watcher_prefixes,
                graceful_offline=False,
            )
        except requests.RequestException as exc:
            if not graceful_offline:
                raise
            logger.warning("ActivityWatch offline during incremental sync (%s): %s", self.base_url, exc)
            return SyncBatchResult(
                online=False,
                base_url=self.base_url,
                discovered_buckets=[],
                events=[],
                cursor_state=active_cursor.to_dict(),
                error=str(exc),
            )

        collected: list[dict[str, Any]] = []
        for bucket_id, meta in sorted(buckets.items()):
            win_start, win_end = active_cursor.get_window(
                bucket_id=bucket_id,
                now_utc=sync_end,
                initial_lookback_hours=initial_lookback_hours,
            )
            bucket_events = self.fetch_bucket_events(
                bucket_id=bucket_id,
                start_utc=win_start,
                end_utc=win_end,
                bucket_meta=meta,
                graceful_offline=graceful_offline,
            )
            collected.extend(bucket_events)
            active_cursor.advance(bucket_id, win_end)

        collected.sort(key=lambda ev: (ev["start_ts"], ev["end_ts"], ev["event_uid"]))
        return SyncBatchResult(
            online=True,
            base_url=self.base_url,
            discovered_buckets=sorted(buckets.keys()),
            events=collected,
            cursor_state=active_cursor.to_dict(),
            error=None,
        )
