"""
RescueTime 5-Level Taxonomy (`-2` to `+2`) + Official OpenAI Context Classifier.

Maps every Desktop Application, Website Domain, and Window/Tab Title onto:
  +2 : Very Productive (weight 1.00) — IDEs, Terminals, GitHub, LeetCode, Coursera, Coding/Math Docs
  +1 : Productive      (weight 0.75) — Notion, Docs, Notes, Preview, Stack Overflow, Slack, LifeAnalytics
   0 : Neutral         (weight 0.50) — Finder, System Settings, Calendar, Blank Browser Tab
  -1 : Distracting     (weight 0.25) — Shopping, News, Casual Messengers (Zalo, Telegram, Messenger)
  -2 : Very Distracting(weight 0.00) — Facebook, TikTok, Instagram, Netflix, Reddit, Games, Entertainment
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

VALID_CATEGORIES = (
    "Coding",
    "Education",
    "Productivity",
    "Neutral",
    "Personal",
    "Social Media",
    "Entertainment",
    "Other",
)

LEVEL_LABELS: dict[int, str] = {
    2: "Very Productive (+2)",
    1: "Productive (+1)",
    0: "Neutral (0)",
    -1: "Distracting (-1)",
    -2: "Very Distracting (-2)",
}

LEVEL_WEIGHTS: dict[int, float] = {
    2: 1.00,
    1: 0.75,
    0: 0.50,
    -1: 0.25,
    -2: 0.00,
}

DEFAULT_BLOCKED_DOMAINS: list[str] = [
    "facebook.com",
    "fb.com",
    "m.facebook.com",
    "web.facebook.com",
    "tiktok.com",
    "instagram.com",
    "threads.net",
    "x.com",
    "twitter.com",
    "netflix.com",
    "reddit.com",
    "twitch.tv",
    "9gag.com",
    "chess.com",
    "lichess.org",
    "poki.com",
    "crazygames.com",
    "itch.io",
    "steampowered.com",
    "epicgames.com",
    "riotgames.com",
    "roblox.com",
    "miniclip.com",
    "shopee.vn",
    "lazada.vn",
]

DEFAULT_BLOCKED_APPS: list[str] = [
    "Chess",
    "Steam",
    "Epic Games Launcher",
    "Roblox",
    "Minecraft",
    "Battle.net",
    "GeForceNOW",
    "Apple Arcade",
    "TV",
]

_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_URL_RE = re.compile(r"https?://[^\s]+")
_SECRET_PARAMS = {
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "secret",
    "password",
    "session",
    "code",
    "auth",
}

_PLUS_2_APPS = (
    "visual studio code",
    "vscode",
    "cursor",
    "antigravity",
    "pycharm",
    "intellij",
    "webstorm",
    "goland",
    "clion",
    "rustrover",
    "xcode",
    "android studio",
    "terminal",
    "iterm",
    "iterm2",
    "warp",
    "alacritty",
    "kitty",
    "dbeaver",
    "datagrip",
    "pgadmin",
    "postman",
    "jupyter",
)

_PLUS_2_DOMAINS = (
    "github.com",
    "gitlab.com",
    "leetcode.com",
    "hackerrank.com",
    "codeforces.com",
    "coursera.org",
    "edx.org",
    "udemy.com",
    "quizlet.com",
    "kaggle.com",
    "arxiv.org",
    "scholar.google",
    "docs.python.org",
    "fastapi.tiangolo.com",
    "postgresql.org",
    "developer.mozilla.org",
)

_ACADEMIC_CODING_KEYWORDS = (
    "algorithm",
    "thuật toán",
    "lập trình",
    "python",
    "fastapi",
    "sql",
    "postgresql",
    "docker",
    "kubernetes",
    "react",
    "typescript",
    "machine learning",
    "deep learning",
    "linear algebra",
    "calculus",
    "xác suất",
    "thống kê",
    "lecture",
    "bài giảng",
    "giáo trình",
    "ôn thi",
    "seminar",
    "documentation",
    "pull request",
    "commit",
    "debug",
)

_PLUS_1_MARKERS = (
    "lifeanalytics",
    "localhost:8501",
    "127.0.0.1:8501",
    "localhost:8000",
    "127.0.0.1:8000",
    "notion",
    "obsidian",
    "preview",
    "notes",
    "linear",
    "jira",
    "docs.google.com",
    "google docs",
    "sheets",
    "slides",
    "stackoverflow.com",
    "stack overflow",
    "slack",
    "zoom",
    "anki",
    "word",
    "excel",
    "powerpoint",
)

_SAFE_SEARCH_DOMAINS = (
    "google.com",
    "google.com.vn",
    "duckduckgo.com",
    "bing.com",
)

_MINUS_2_MARKERS = (
    "facebook.com",
    "fb.com",
    "facebook",
    "tiktok.com",
    "tiktok",
    "instagram.com",
    "instagram",
    "threads.net",
    "x.com",
    "twitter.com",
    "9gag.com",
    "chess.com",
    "lichess.org",
    "poki.com",
    "crazygames.com",
    "itch.io",
    "steampowered.com",
    "epicgames.com",
    "riotgames.com",
    "roblox.com",
    "miniclip.com",
    "netflix.com",
    "netflix",
    "reddit.com",
    "reddit",
    "twitch.tv",
    "twitch",
    "chess",
    "steam",
    "epic games",
    "roblox",
    "minecraft",
    "battle.net",
    "geforcenow",
    "apple arcade",
    "valorant",
    "league of legends",
    "genshin",
    "xem phim",
    "music video",
    "mv ",
    "gaming",
)

_MINUS_1_MARKERS = (
    "shopee.vn",
    "shopee",
    "lazada.vn",
    "lazada",
    "tiki.vn",
    "amazon.com",
    "zalo",
    "telegram",
    "messenger.com",
    "messenger",
    "discord",
    "vnexpress",
    "kenh14",
    "dantri",
    "tuoitre",
    "mua sắm",
    "du lịch",
)

_NEUTRAL_APPS = (
    "finder",
    "system settings",
    "system preferences",
    "activity monitor",
    "calendar",
    "rescuetime",
    "loginwindow",
    "dock",
    "spotlight",
)

_BROWSERS = (
    "google chrome",
    "chrome",
    "safari",
    "brave browser",
    "arc",
    "microsoft edge",
    "firefox",
)


def scrub_prompt_pii(text: str) -> str:
    """Redact emails and sensitive URL tokens before any external OpenAI API call."""
    if not text:
        return ""

    def _clean_url(match: re.Match[str]) -> str:
        raw = match.group(0)
        try:
            parsed = urlparse(raw)
            if parsed.query:
                safe_q = [
                    (k, "[REDACTED]" if k.lower() in _SECRET_PARAMS else v)
                    for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                ]
                return urlunparse(parsed._replace(query=urlencode(safe_q)))
        except ValueError:
            pass
        return raw

    cleaned = _URL_RE.sub(_clean_url, text)
    return _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)


def _pack_classification(
    category: str,
    level: int,
    confidence: float,
    source: str = "rule_based",
) -> dict[str, Any]:
    clamped = max(-2, min(2, int(level)))
    return {
        "category": category,
        "productivity_level": clamped,
        "level_label": LEVEL_LABELS[clamped],
        "weight": LEVEL_WEIGHTS[clamped],
        "confidence": round(float(confidence), 2),
        "source": source,
    }


def classify_rescuetime_activity(
    app_name: str = "",
    domain: str = "",
    title: str = "",
    app_category: str = "",
    custom_overrides: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Map `(app_name, domain, title, app_category)` onto RescueTime's 5-level scale (`-2`..`+2`)
    and 8 semantic categories in <0.1ms.
    """
    app_l = (app_name or "").strip().lower()
    dom_l = (domain or "").strip().lower()
    tit_l = (title or "").strip().lower()
    cat_l = (app_category or "").strip().lower()
    combined = f"{app_l} {dom_l} {tit_l}".strip()

    if not combined and not cat_l:
        return _pack_classification("Neutral", 0, 0.60)

    # 1. User custom rules override everything
    if custom_overrides:
        for pattern, spec in custom_overrides.items():
            pat_l = pattern.strip().lower()
            if pat_l and pat_l in combined:
                lvl = int(spec.get("productivity_level", 0))
                cat = str(spec.get("category") or ("Productivity" if lvl > 0 else "Other"))
                return _pack_classification(cat, lvl, 1.0, source="user_override")

    # 2. LifeAnalytics dashboard / local dev server -> +1 Productive
    if any(
        k in combined
        for k in (
            "lifeanalytics",
            "deep-work-time.streamlit.app",
            "focustime_blocked",
            "localhost:8501",
            "127.0.0.1:8501",
            "localhost:8000",
            "127.0.0.1:8000",
        )
    ):
        return _pack_classification("Productivity", 1, 0.96)

    # 2.5 Native macOS LSApplicationCategoryType Games & Entertainment (e.g. Chess.app -> board-games)
    if ("game" in cat_l or "entertainment" in cat_l) and not any(b in app_l for b in _BROWSERS):
        return _pack_classification("Entertainment", -2, 0.97)
    if app_l in {"chess", "tv", "steam", "roblox", "minecraft", "epic games launcher", "battle.net", "geforcenow"}:
        return _pack_classification("Entertainment", -2, 0.97)

    # 3. Exact IDE / Terminal match -> +2 Very Productive
    if app_l == "code" or any(ide in app_l for ide in _PLUS_2_APPS):
        return _pack_classification("Coding", 2, 0.96)

    # 4. Very Distracting (-2) social / video entertainment
    if "youtube.com/shorts" in combined or "#shorts" in combined:
        return _pack_classification("Entertainment", -2, 0.96)

    if "youtube.com" in combined or "youtu.be" in combined:
        if any(kw in combined for kw in _ACADEMIC_CODING_KEYWORDS):
            return _pack_classification("Education", 2, 0.90)
        return _pack_classification("Entertainment", -2, 0.88)

    is_safe_or_productive_domain = bool(dom_l) and (
        any(dom_l == sd or dom_l.endswith(f".{sd}") for sd in _SAFE_SEARCH_DOMAINS)
        or dom_l == "deep-work-time.streamlit.app"
        or dom_l.endswith(".deep-work-time.streamlit.app")
        or any(d in dom_l for d in _PLUS_2_DOMAINS)
    )
    app_and_dom = f"{app_l} {dom_l}".strip()
    minus_2_in_app_or_dom = any(m in app_and_dom for m in _MINUS_2_MARKERS)
    minus_2_in_title = (not is_safe_or_productive_domain) and any(m in tit_l for m in _MINUS_2_MARKERS)
    if minus_2_in_app_or_dom or minus_2_in_title:
        cat_src = app_and_dom if minus_2_in_app_or_dom else combined
        cat = "Social Media" if any(s in cat_src for s in ("facebook", "tiktok", "instagram", "threads", "reddit")) else "Entertainment"
        return _pack_classification(cat, -2, 0.94)

    # 5. +2 Domains & Academic/Coding context (including ChatGPT/Claude/Docs used for study/code)
    if any(d in dom_l or d in combined for d in _PLUS_2_DOMAINS):
        cat = "Coding" if any(c in combined for c in ("github", "gitlab", "leetcode", "hackerrank", "python", "fastapi", "postgresql", "mozilla")) else "Education"
        return _pack_classification(cat, 2, 0.93)

    if any(kw in combined for kw in _ACADEMIC_CODING_KEYWORDS):
        cat = "Coding" if any(c in combined for c in ("python", "fastapi", "sql", "docker", "react", "typescript", "lập trình", "thuật toán", "commit", "pull request", "debug")) else "Education"
        return _pack_classification(cat, 2, 0.88)

    # 6. +1 Productive Workspace / Docs / Collaboration
    if any(m in combined for m in _PLUS_1_MARKERS):
        return _pack_classification("Productivity", 1, 0.88)

    if any(ai in combined for ai in ("chatgpt.com", "openai.com", "claude.ai", "gemini.google")):
        return _pack_classification("Productivity", 1, 0.82)

    # 7. -1 Distracting Shopping / News / Casual Chat
    if any(m in combined for m in _MINUS_1_MARKERS):
        cat = "Social Media" if any(c in combined for c in ("zalo", "telegram", "messenger", "discord")) else "Personal"
        return _pack_classification(cat, -1, 0.86)

    # 8. 0 Neutral OS utilities or Browser with blank/new-tab context
    if any(na in app_l for na in _NEUTRAL_APPS):
        return _pack_classification("Neutral", 0, 0.90)

    if any(b in app_l for b in _BROWSERS) and (not dom_l or dom_l in ("newtab", "extensions", "blank")) and (
        not tit_l or tit_l in ("new tab", "tab mới", "google chrome", "safari", "untitled")
    ):
        return _pack_classification("Neutral", 0, 0.85)

    return _pack_classification("Other", 0, 0.45)


def classify_activity_rule_based(title: str, notes: str = "") -> dict[str, Any]:
    """Backward-compatible rule classifier returning category + 5-level RescueTime rating."""
    return classify_rescuetime_activity(app_name="", domain="", title=f"{title} {notes}".strip())


def _resolve_default_openai_key() -> str:
    """Resolve `OPENAI_API_KEY` from process env or local git-ignored `.env` / `secrets.toml`."""
    env_val = os.getenv("OPENAI_API_KEY", "").strip()
    if env_val:
        return env_val

    repo_root = Path(__file__).resolve().parents[1]
    dotenv_path = repo_root / ".env"
    if dotenv_path.is_file():
        try:
            for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if line.startswith("OPENAI_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            pass

    secrets_path = repo_root / ".streamlit" / "secrets.toml"
    if secrets_path.is_file():
        try:
            parsed = tomllib.loads(secrets_path.read_text(encoding="utf-8", errors="ignore"))
            val = str(parsed.get("OPENAI_API_KEY", "")).strip()
            if val:
                return val
        except Exception:
            pass
    return ""


class OpenAIStudyCoach:
    """
    Production OpenAI Smart Context Classifier & RescueTime Coach (`gpt-4o-mini`).
    Reads `OPENAI_API_KEY` from constructor argument or environment — never hardcoded.
    """

    OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"
    _shared_cache: dict[str, Any] = {}
    _shared_cache_lock = threading.Lock()
    _MAX_SHARED_CACHE = 2048

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_sec: float = 15.0,
    ) -> None:
        resolved_key = (
            api_key.strip() if api_key is not None else _resolve_default_openai_key()
        )
        self.api_key = resolved_key
        self.model = (model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")).strip()
        self.timeout_sec = timeout_sec
        self.last_used_remote_call = False
        self._cache = OpenAIStudyCoach._shared_cache

    @classmethod
    def _cache_get(cls, key: str) -> dict[str, Any] | None:
        with cls._shared_cache_lock:
            hit = cls._shared_cache.get(key)
            return dict(hit) if hit is not None else None

    @classmethod
    def _cache_set(cls, key: str, value: dict[str, Any]) -> None:
        with cls._shared_cache_lock:
            if len(cls._shared_cache) >= cls._MAX_SHARED_CACHE:
                # Evict oldest entry (Python 3.7+ dict preserves insertion order)
                cls._shared_cache.pop(next(iter(cls._shared_cache)), None)
            cls._shared_cache[key] = dict(value)

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _cache_key(self, namespace: str, payload: str) -> str:
        return hashlib.sha256(f"{namespace}|{self.model}|{payload}".encode("utf-8")).hexdigest()

    def classify_activity(
        self,
        title: str,
        notes: str = "",
        app_name: str = "",
        domain: str = "",
        app_category: str = "",
        custom_overrides: dict[str, dict[str, Any]] | None = None,
        allow_remote: bool = True,
    ) -> dict[str, Any]:
        """Classify using <0.1ms RescueTime rules first; call OpenAI once (cached) if ambiguous."""
        self.last_used_remote_call = False
        rule_res = classify_rescuetime_activity(
            app_name=app_name,
            domain=domain,
            title=f"{title} {notes}".strip(),
            app_category=app_category,
            custom_overrides=custom_overrides,
        )
        if rule_res["confidence"] >= 0.80 or not self.is_configured:
            return rule_res

        safe_ctx = scrub_prompt_pii(f"App={app_name} | Domain={domain} | Title={title} {notes}")[:320]
        ckey = self._cache_key("rt_classify_v3", safe_ctx)
        cached = self._cache_get(ckey)
        if cached is not None:
            return cached
        if not allow_remote:
            return rule_res

        prompt = (
            "Phân loại hoạt động máy tính/trình duyệt theo thang RescueTime:\n"
            f"- category thuộc: {', '.join(VALID_CATEGORIES)}\n"
            "- productivity_level thuộc [-2, -1, 0, 1, 2] (+2 Rất hiệu quả, +1 Hiệu quả, 0 Trung tính, -1 Xao nhãng, -2 Rất xao nhãng).\n"
            'Trả về JSON: {"category": "...", "productivity_level": 0, "confidence": 0.85}\n'
            f"Ngữ cảnh: {safe_ctx}"
        )
        try:
            self.last_used_remote_call = True
            resp = requests.post(
                self.OPENAI_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": "You are a RescueTime JSON activity classifier."},
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
            cat = parsed.get("category", "Other")
            if cat not in VALID_CATEGORIES:
                cat = "Other"
            lvl = int(parsed.get("productivity_level", 0))
            result = _pack_classification(
                category=cat,
                level=lvl,
                confidence=float(parsed.get("confidence", 0.85)),
                source=f"openai:{self.model}",
            )
            self._cache_set(ckey, result)
            return dict(result)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return rule_res

    def generate_study_insights(
        self,
        metrics_summary: dict[str, Any],
        focus_breakdown: dict[str, Any],
        sessions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Generate RescueTime + Focus Score coaching in Vietnamese grounded in real metrics."""
        study_h = float(metrics_summary.get("study_hours", 0.0))
        goal_h = float(metrics_summary.get("study_goal_hours", 4.0))
        pulse = float(metrics_summary.get("productivity_pulse", focus_breakdown.get("total_score", 0.0)))
        switches = int(metrics_summary.get("tab_switches", metrics_summary.get("context_switches", 0)))
        peak_window = str(metrics_summary.get("peak_window", "Chưa xác định"))
        score = float(focus_breakdown.get("total_score", 0.0))
        band = str(focus_breakdown.get("band_label", "Trung bình"))

        safe_sessions = [
            {
                "app": scrub_prompt_pii(str(s.get("app_name") or s.get("source") or "Web"))[:40],
                "title": scrub_prompt_pii(str(s.get("title", "")))[:80],
                "category": str(s.get("category", "Productivity")),
                "level": int(s.get("productivity_level", 0)),
                "minutes": round(float(s.get("duration_sec", 0.0)) / 60.0, 1),
            }
            for s in (sessions or [])[:15]
        ]

        fallback_advice = (
            f"**Tổng hợp nhịp làm việc thực nghiệm ({len(safe_sessions)} hoạt động):** "
            f"**Productivity Pulse = {pulse:.1f}/100**, **Focus Score = {score:.1f}/100 ({band})**, "
            f"**Tập trung sâu = {study_h:.2f}/{goal_h:.1f} giờ**, **{switches} lần chuyển ngữ cảnh**, "
            f"khung giờ hiệu suất đỉnh tại **{peak_window}**.\n\n"
            "- **Khuyến nghị 1:** Bật **Khiên Hyper Focus** trong khung giờ hiệu suất đỉnh để khóa tạm thời các trang gây đứt mạch (`-2`).\n"
            "- **Khuyến nghị 2:** Gom các lần kiểm tra tin nhắn (`-1`) vào cuối mỗi chu kỳ làm việc sâu 50 phút.\n\n"
            "*(Lưu ý phương pháp: Phân tích phản ánh tương quan hành vi quan sát được — Correlation != Causation.)*"
        )

        if not self.is_configured:
            return {
                "provider": "deterministic_statistical_fallback",
                "model": "rescuetime_stats_v3",
                "insight_markdown": fallback_advice,
                "disclaimer": "Correlation != Causation",
            }

        serialized = json.dumps(
            {
                "productivity_pulse": round(pulse, 1),
                "focus_score": score,
                "focus_work_hours": round(study_h, 2),
                "goal_hours": round(goal_h, 2),
                "context_switches": switches,
                "peak_window": peak_window,
                "top_activities": safe_sessions,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        ckey = self._cache_key("rt_insights_v3", serialized)
        self.last_used_remote_call = False
        cached_ins = self._cache_get(ckey)
        if cached_ins is not None:
            return cached_ins

        system_msg = (
            "Bạn là Cố vấn Hiệu suất Cá nhân của hệ thống LifeAnalytics RescueTime AI. "
            "Chỉ phân tích dựa trên số liệu thực tế được cung cấp (không bịa đặt số liệu). "
            "Đưa ra 3 khuyến nghị hành động ngắn gọn bằng tiếng Việt (tối ưu Productivity Pulse, FocusTime, "
            "giảm chuyển đổi ngữ cảnh) và kết thúc bằng lưu ý: Correlation != Causation."
        )
        try:
            self.last_used_remote_call = True
            resp = requests.post(
                self.OPENAI_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0.3,
                    "max_tokens": 450,
                    "messages": [
                        {"role": "system", "content": system_msg},
                        {"role": "user", "content": f"Số liệu RescueTime thực tế hôm nay:\n{serialized}"},
                    ],
                },
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            advice_md = resp.json()["choices"][0]["message"]["content"].strip()
            out = {
                "provider": "openai",
                "model": self.model,
                "insight_markdown": advice_md,
                "disclaimer": "Correlation != Causation",
            }
            self._cache_set(ckey, out)
            return dict(out)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return {
                "provider": "deterministic_fallback_on_api_error",
                "model": self.model,
                "insight_markdown": fallback_advice,
                "disclaimer": "Correlation != Causation",
            }

    def generate_live_nudge(
        self,
        current_activity: dict[str, Any],
        today_summary: dict[str, Any],
        focustime: dict[str, Any] | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """
        Produce a proactive real-time Vietnamese AI suggestion for Tab 1 & the macOS Menu Bar
        tailored to the exact foreground app/tab currently open.
        """
        ft = focustime or {}
        ft_active = bool(ft.get("is_active", False))

        safe_app = scrub_prompt_pii(str(current_activity.get("app_name") or "macOS"))[:60]
        safe_dom = scrub_prompt_pii(str(current_activity.get("domain") or ""))[:80]
        safe_title = scrub_prompt_pii(str(current_activity.get("title") or safe_app))[:110]
        lvl = int(current_activity.get("productivity_level", 0))
        streak_sec = float(current_activity.get("streak_sec", 0.0))

        pulse = float(today_summary.get("productivity_pulse", 0.0))
        focus_min = round(float(today_summary.get("focus_work_sec", 0.0)) / 60.0, 1)
        dist_min = round(float(today_summary.get("distracting_sec", 0.0)) / 60.0, 1)
        d_shifts = float(today_summary.get("distraction_shifts_per_hour", 0.0))
        now_iso = datetime.now(timezone.utc).isoformat()

        target_label = f"{safe_app} ({safe_dom})" if safe_dom else safe_app
        streak_min = int(round(streak_sec / 60.0))

        if streak_sec >= 3000:
            default_action = "take_break"
            fb_headline = f"Bạn đã tập trung liên tục {streak_min} phút trên {target_label}"
            fb_suggestion = (
                "Não bộ xử lý sâu hiệu quả nhất theo chu kỳ Ultradian 50 phút. "
                "Hãy rời màn hình nghỉ mắt 5 phút và uống nước trước khi bước vào chu kỳ tiếp theo."
            )
        elif lvl < 0 and not ft_active:
            default_action = "start_focustime"
            fb_headline = f"Đang mở nội dung giải trí trên {target_label}"
            fb_suggestion = (
                f"Hôm nay bạn đã có {dist_min:.0f} phút phân tán ({d_shifts:.1f} lần rời mạch/giờ). "
                "Bật Khiên Hyper Focus bên cạnh để tạm khóa mạng xã hội và quay lại đầu việc chính."
            )
        elif lvl > 0:
            default_action = "keep_going"
            fb_headline = f"Đang giữ mạch tập trung sâu trên {target_label}"
            fb_suggestion = (
                f"Bạn đã tích lũy {focus_min:.1f} phút làm việc sâu (nhịp hiệu suất {pulse:.0f}/100). "
                "Hãy duy trì cửa sổ hiện tại thêm 20 đến 25 phút và hoãn kiểm tra tin nhắn."
            )
        else:
            default_action = "start_focustime" if (pulse < 55.0 and not ft_active) else "keep_going"
            fb_headline = f"Đang mở {target_label}, nhịp hiệu suất đạt {pulse:.0f}/100"
            fb_suggestion = (
                f"Thời lượng tập trung sâu hôm nay đang ở mức {focus_min:.1f} phút. "
                "Chọn một đầu việc quan trọng nhất trong 25 phút tới trên trình soạn thảo mã hoặc tài liệu học."
            )

        fallback_obj = {
            "headline": fb_headline,
            "suggestion": fb_suggestion,
            "recommended_action": default_action,
            "provider": "rule_fallback",
            "updated_at": now_iso,
        }

        self.last_used_remote_call = False
        if not self.is_configured:
            return fallback_obj

        bucket_90s = int(streak_sec // 90)
        ctx_payload = json.dumps(
            {
                "app": safe_app,
                "domain": safe_dom,
                "title": safe_title,
                "level": lvl,
                "streak_bucket": bucket_90s,
                "pulse": round(pulse, 0),
                "focus_min": focus_min,
                "dist_min": dist_min,
                "distraction_shifts_hr": round(d_shifts, 1),
                "focustime_active": ft_active,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        ckey = self._cache_key("live_nudge_v6", ctx_payload)
        if not force_refresh:
            cached = self._cache_get(ckey)
            if cached is not None:
                return cached

        sys_prompt = (
            "Bạn là AI Coach thời gian thực của ứng dụng macOS LifeAnalytics (kiểu RescueTime AI). "
            "Dựa trên ứng dụng/tab người dùng ĐANG MỞ ngay lúc này và chỉ số hôm nay, hãy trả về JSON: "
            '{"headline": "1 câu tiêu đề tiếng Việt ngắn gọn nhắc đúng tên app/web đang mở", '
            '"suggestion": "2 câu gợi ý hành động cực kỳ cụ thể cho 15-25 phút tới bằng tiếng Việt", '
            '"recommended_action": "start_focustime hoặc keep_going hoặc take_break"}. '
            "Tuyệt đối không bịa số liệu ngoài JSON đầu vào."
        )
        try:
            self.last_used_remote_call = True
            resp = requests.post(
                self.OPENAI_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0.4,
                    "max_tokens": 220,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": f"Trạng thái trực tiếp:\n{ctx_payload}"},
                    ],
                },
                timeout=6.0,
            )
            resp.raise_for_status()
            parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
            rec_act = str(parsed.get("recommended_action") or default_action)
            if rec_act not in {"start_focustime", "keep_going", "take_break"}:
                rec_act = default_action
            out = {
                "headline": str(parsed.get("headline") or fb_headline).strip(),
                "suggestion": str(parsed.get("suggestion") or fb_suggestion).strip(),
                "recommended_action": rec_act,
                "provider": f"openai:{self.model}",
                "updated_at": now_iso,
            }
            self._cache_set(ckey, out)
            return dict(out)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return fallback_obj
