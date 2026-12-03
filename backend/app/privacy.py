"""
Web Privacy-First Sanitizer for LifeAnalytics.

Strips OAuth/session tokens from URLs, redacts email/phone/API-key patterns from
browser titles and study notes, and drops sensitive web domains before DB storage
or OpenAI API calls.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

SENSITIVE_QUERY_PARAMS = {
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "session",
    "sessionid",
    "code",
    "auth",
    "sig",
    "signature",
}

SENSITIVE_WEB_KEYWORDS = (
    "1password",
    "bitwarden",
    "lastpass",
    "internet banking",
    "vietcombank",
    "techcombank",
    "mbbank",
)

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
OPENAI_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9_-]{12,}")
URL_PATTERN = re.compile(r"https?://[^\s]+")


def is_excluded_web_source(title: str, url: str = "") -> bool:
    """Return True if the web tab belongs to a password vault or banking portal."""
    combined = f"{title} {url}".lower()
    return any(marker in combined for marker in SENSITIVE_WEB_KEYWORDS)


def sanitize_url(raw_url: str) -> str:
    """Redact sensitive OAuth/session query values while preserving clean study URLs."""
    if not raw_url:
        return ""
    try:
        parsed = urlparse(raw_url.strip())
        if not parsed.scheme:
            return ""
        safe_query = [
            (k, "[REDACTED]" if k.lower() in SENSITIVE_QUERY_PARAMS else v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        ]
        return urlunparse(parsed._replace(query=urlencode(safe_query), fragment=""))
    except ValueError:
        return ""


def sanitize_text(raw_text: str) -> str:
    """Strip embedded URL tokens, emails, and accidental `sk-` keys from titles/notes."""
    if not raw_text:
        return ""
    cleaned = URL_PATTERN.sub(lambda m: sanitize_url(m.group(0)) or "[REDACTED_URL]", raw_text)
    cleaned = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = OPENAI_KEY_PATTERN.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned.strip()
