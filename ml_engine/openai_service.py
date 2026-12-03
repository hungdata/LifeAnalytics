"""
Official OpenAI API Service & Hybrid Rule-First Classifier for LifeAnalytics.

Replaces heavy self-trained ML pipelines with:
1. 0ms Bilingual Rule-Based Categorizer (`classify_activity_rule_based`)
2. `OpenAIStudyCoach` (`gpt-4o-mini` via `https://api.openai.com/v1/chat/completions`)
   with PII scrubbing, SHA-256 prompt caching, and deterministic statistical fallback
   when `OPENAI_API_KEY` is not configured.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

VALID_CATEGORIES = (
    "Coding",
    "Education",
    "Productivity",
    "Social Media",
    "Entertainment",
    "Personal",
    "Other",
)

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


def classify_activity_rule_based(title: str, notes: str = "") -> dict[str, Any]:
    """Fast 0ms bilingual (Vietnamese + English) deterministic rule categorizer."""
    text = f"{title} {notes}".lower().strip()
    if not text:
        return {"category": "Other", "confidence": 0.5, "source": "rule_based"}

    rules: list[tuple[str, float, tuple[str, ...]]] = [
        (
            "Coding",
            0.92,
            (
                "github",
                "gitlab",
                "commit",
                "pull request",
                "fastapi",
                "python",
                "sql",
                "docker",
                "leetcode",
                "hackerrank",
                "debug",
                "lập trình",
                "thuật toán",
                "code",
                "api",
                "react",
                "nextjs",
            ),
        ),
        (
            "Education",
            0.90,
            (
                "coursera",
                "edx",
                "udemy",
                "arxiv",
                "kaggle",
                "lecture",
                "bài giảng",
                "ôn thi",
                "giáo trình",
                "học",
                "study",
                "paper",
                "calculus",
                "linear algebra",
                "xác suất",
                "thống kê",
                "seminar",
            ),
        ),
        (
            "Social Media",
            0.94,
            (
                "facebook",
                "tiktok",
                "instagram",
                "threads",
                "twitter",
                "x.com",
                "reddit",
                "zalo",
                "messenger",
            ),
        ),
        (
            "Entertainment",
            0.90,
            ("netflix", "gaming", "valorant", "steam", "twitch", "spotify", "xem phim", "nhạc"),
        ),
        (
            "Productivity",
            0.85,
            ("notion", "obsidian", "google docs", "sheets", "calendar", "lập kế hoạch", "kanban", "anki"),
        ),
        (
            "Personal",
            0.84,
            ("du lịch", "mua sắm", "shopee", "lazada", "ngân sách", "sức khoẻ", "gym"),
        ),
    ]

    for category, conf, keywords in rules:
        if any(kw in text for kw in keywords):
            return {"category": category, "confidence": conf, "source": "rule_based"}

    return {"category": "Other", "confidence": 0.45, "source": "rule_based"}


class OpenAIStudyCoach:
    """
    Production OpenAI Study Coach & Hybrid Classifier (`gpt-4o-mini` by default).
    Reads `OPENAI_API_KEY` from constructor argument or environment — never hardcoded.
    """

    OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_sec: float = 15.0,
    ) -> None:
        resolved_key = (api_key if api_key is not None else os.getenv("OPENAI_API_KEY", "")).strip()
        self.api_key = resolved_key
        self.model = (model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")).strip()
        self.timeout_sec = timeout_sec
        self._cache: dict[str, Any] = {}

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _cache_key(self, namespace: str, payload: str) -> str:
        return hashlib.sha256(f"{namespace}|{self.model}|{payload}".encode("utf-8")).hexdigest()

    def classify_activity(self, title: str, notes: str = "") -> dict[str, Any]:
        """Classify a Web task using 0ms rules first, falling back to OpenAI for ambiguous titles."""
        rule_res = classify_activity_rule_based(title, notes)
        if rule_res["confidence"] >= 0.80 or not self.is_configured:
            return rule_res

        safe_title = scrub_prompt_pii(title)[:200]
        safe_notes = scrub_prompt_pii(notes)[:300]
        ckey = self._cache_key("classify", f"{safe_title}|{safe_notes}")
        if ckey in self._cache:
            return dict(self._cache[ckey])

        prompt = (
            "Phân loại hoạt động Web sau vào ĐÚNG 1 danh mục trong danh sách: "
            f"{', '.join(VALID_CATEGORIES)}. "
            'Trả về JSON dạng {"category": "...", "confidence": 0.0-1.0}.\n'
            f"Tiêu đề: {safe_title}\nGhi chú: {safe_notes}"
        )
        try:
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
                        {"role": "system", "content": "You are a precise JSON activity classifier."},
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            cat = parsed.get("category", "Other")
            if cat not in VALID_CATEGORIES:
                cat = "Other"
            result = {
                "category": cat,
                "confidence": float(parsed.get("confidence", 0.85)),
                "source": f"openai:{self.model}",
            }
            self._cache[ckey] = result
            return dict(result)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return rule_res

    def generate_study_insights(
        self,
        metrics_summary: dict[str, Any],
        focus_breakdown: dict[str, Any],
        sessions: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Generate personalized Vietnamese study advice grounded strictly in observed metrics.
        Falls back cleanly to deterministic statistical insights if no OpenAI key is configured.
        """
        study_h = float(metrics_summary.get("study_hours", 0.0))
        goal_h = float(metrics_summary.get("study_goal_hours", 4.0))
        tab_switches = int(metrics_summary.get("tab_switches", 0))
        peak_window = str(metrics_summary.get("peak_window", "Chưa xác định"))
        score = float(focus_breakdown.get("total_score", 0.0))
        band = str(focus_breakdown.get("band_label", "Trung bình"))

        safe_sessions = [
            {
                "title": scrub_prompt_pii(str(s.get("title", "")))[:80],
                "category": str(s.get("category", "Education")),
                "minutes": round(float(s.get("duration_sec", 0.0)) / 60.0, 1),
                "tab_switches": int(s.get("tab_switches", 0)),
            }
            for s in (sessions or [])[:12]
        ]

        fallback_advice = (
            f"📊 **Tổng hợp thực nghiệm ({len(safe_sessions)} phiên Web):** Bạn đã tích luỹ "
            f"**{study_h:.2f}/{goal_h:.1f} giờ** học tập & lập trình, đạt **Focus Score {score:.1f}/100 ({band})** "
            f"với **{tab_switches} lần chuyển tab** và khung giờ tập trung tốt nhất tại **{peak_window}**.\n\n"
            "- **Khuyến nghị 1:** Giữ các phiên Deep Work liên tục tối thiểu 45–50 phút và đóng sẵn các tab mạng xã hội trước khi bấm giờ.\n"
            "- **Khuyến nghị 2:** Ưu tiên xếp môn khó hoặc bài tập thuật toán vào đúng khung giờ vàng đã ghi nhận.\n"
            "*(Lưu ý khoa học: Nhận định phản ánh mối tương quan thống kê quan sát được — Correlation ≠ Causation.)*"
        )

        if not self.is_configured:
            return {
                "provider": "deterministic_statistical_fallback",
                "model": "rule_stats_v2",
                "insight_markdown": fallback_advice,
                "disclaimer": "Correlation != Causation (Thống kê mô tả, chưa cấu hình OPENAI_API_KEY).",
            }

        payload_obj = {
            "study_hours": round(study_h, 2),
            "study_goal_hours": round(goal_h, 2),
            "tab_switches": tab_switches,
            "peak_window": peak_window,
            "focus_score": score,
            "band": band,
            "recent_sessions": safe_sessions,
        }
        serialized = json.dumps(payload_obj, ensure_ascii=False, sort_keys=True)
        ckey = self._cache_key("insights", serialized)
        if ckey in self._cache:
            return dict(self._cache[ckey])

        system_msg = (
            "Bạn là Cố vấn Hiệu suất Học tập Cá nhân của nền tảng Web LifeAnalytics. "
            "Chỉ phân tích dựa trên con số thực tế được cung cấp (tuyệt đối không bịa số liệu). "
            "Viết bằng tiếng Việt súc tích (3 gạch đầu dòng hành động cụ thể) và luôn kết thúc bằng "
            "lưu ý khoa học: Tương quan thống kê không đồng nghĩa với quan hệ nhân quả (Correlation != Causation)."
        )
        try:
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
                        {"role": "user", "content": f"Dữ liệu hành vi Web thực tế:\n{serialized}"},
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
            self._cache[ckey] = out
            return dict(out)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return {
                "provider": "deterministic_fallback_on_api_error",
                "model": self.model,
                "insight_markdown": fallback_advice,
                "disclaimer": "Correlation != Causation",
            }
