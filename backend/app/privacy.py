"""
Privacy-First Sanitizer for LifeAnalytics RescueTime AI System.

Strips OAuth/session tokens from URLs, redacts email/API-key patterns from window/tab
titles, and ignores sensitive password managers (`1Password`, `Bitwarden`, `Keychain Access`)
and banking portals before storage or OpenAI API calls.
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

SENSITIVE_APP_AND_DOMAIN_KEYWORDS = (
    "1password",
    "bitwarden",
    "keychain access",
    "keepassxc",
    "keepass",
    "lastpass",
    "dashlane",
    "proton pass",
    "nordpass",
    "roboform",
    "enpass",
    "authy",
    "windows security",
    "credential manager",
    "windows credential",
    "credentialuibroker",
    "vaultcmd",
    "microsoft authenticator",
    "windows hello",
    "quản lý thông tin xác thực",
    "bảo mật windows",
    "internet banking",
    "vietcombank",
    "techcombank",
    "mbbank",
)

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
OPENAI_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9_-]{12,}")
URL_PATTERN = re.compile(r"https?://[^\s]+")
WINDOWS_USER_PATH_PATTERN = re.compile(
    r"(?i)(?:"
    r"(?<![A-Za-z0-9])(?:\\\\[?.]\\)?[a-z]:[\\/]users[\\/]"
    r"|\\\\[^\\/\s\"']+[\\/](?:[a-z]\$[\\/])?users[\\/]"
    r"|\\device\\harddiskvolume\d+\\users\\"
    r")[^\\/\s\"':;|<>?*]+[\\/]?"
)


def is_excluded_web_source(title: str, url: str = "", app_name: str = "") -> bool:
    """Return True if the app, domain, or title belongs to a password vault or banking portal."""
    combined = f"{app_name} {title} {url}".lower()
    return any(marker in combined for marker in SENSITIVE_APP_AND_DOMAIN_KEYWORDS)


def sanitize_url(raw_url: str) -> str:
    """Redact sensitive OAuth/session query values while preserving clean study/coding URLs."""
    if not raw_url:
        return ""
    try:
        parsed = urlparse(raw_url.strip())
        if not parsed.scheme:
            return ""
        safe_path = parsed.path
        if parsed.scheme.lower() == "file" and safe_path:
            safe_path = re.sub(
                r"(?i)(/[a-z]:/users/)[^/\s\"']+(/?)",
                r"\1[REDACTED_USER]\2",
                safe_path,
            )
        safe_query = [
            (k, "[REDACTED]" if k.lower() in SENSITIVE_QUERY_PARAMS else v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        ]
        return urlunparse(parsed._replace(path=safe_path, query=urlencode(safe_query), fragment=""))
    except ValueError:
        return ""


def sanitize_text(raw_text: str) -> str:
    """Strip embedded URL tokens, Windows user paths, emails, and accidental `sk-` keys from titles/notes."""
    if not raw_text:
        return ""
    cleaned = URL_PATTERN.sub(lambda m: sanitize_url(m.group(0)) or "[REDACTED_URL]", raw_text)
    cleaned = WINDOWS_USER_PATH_PATTERN.sub(lambda _m: "C:\\Users\\[REDACTED_USER]\\", cleaned)
    cleaned = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = OPENAI_KEY_PATTERN.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned.strip()
