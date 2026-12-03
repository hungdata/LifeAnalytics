"""Local-First & Privacy-First PII Sanitizer for LifeAnalytics.

Guarantees:
1. Blacklisted sensitive apps (password managers, banking/e-wallets, private/incognito
   browsers) are intercepted and excluded BEFORE persistence or network sync.
2. URL query secrets (OAuth `code`, `access_token`, `id_token`, `api_key`, `session_id`,
   fragments, and userinfo credentials) are stripped, leaving only safe path + domain.
3. Window titles are scrubbed of email addresses, phone numbers, JWT/Bearer/API tokens,
   user home directory usernames, and sensitive secret filenames (`.env`, `id_rsa`, etc.).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

DEFAULT_BLACKLISTED_APP_PATTERNS: tuple[str, ...] = (
    # Password managers & authenticators
    "1password",
    "onepassword",
    "bitwarden",
    "keepass",
    "keepassxc",
    "lastpass",
    "dashlane",
    "keychain access",
    "authenticator",
    "authy",
    # Banking, fintech, and crypto wallets
    "vietcombank",
    "techcombank",
    "mbbank",
    "bidv",
    "vpbank",
    "tpbank",
    "vietinbank",
    "agribank",
    "sacombank",
    "momo",
    "zalopay",
    "vnpay",
    "metamask",
    "trust wallet",
    "ledger live",
    "binance",
    # Privacy browsers
    "tor browser",
)

PRIVATE_WINDOW_MARKERS: tuple[str, ...] = (
    "(incognito)",
    "- incognito",
    "(inprivate)",
    "- inprivate",
    "(private browsing)",
    "— private browsing",
    "- private browsing",
)

SENSITIVE_QUERY_KEYS: frozenset[str] = frozenset(
    {
        "access_token",
        "refresh_token",
        "id_token",
        "token",
        "auth",
        "auth_token",
        "authorization",
        "code",
        "oauth_token",
        "oauth_verifier",
        "api_key",
        "apikey",
        "key",
        "secret",
        "client_secret",
        "password",
        "passwd",
        "pwd",
        "session",
        "session_id",
        "sessionid",
        "sid",
        "jwt",
        "sig",
        "signature",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "x-goog-signature",
    }
)

# Regex patterns for PII & credential scrubbing
_JWT_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"
)
_INLINE_SECRET_KV_RE = re.compile(
    r"(?i)\b(?:access_token|refresh_token|id_token|oauth_token|api_key|apikey|"
    r"client_secret|password|passwd|secret|session_id|token|code)\s*[=:]\s*([^\s&;\"']+)"
)
_API_KEY_PREFIX_RE = re.compile(
    r"\b(?:Bearer\s+[A-Za-z0-9._~+/-]+=*|sk-[A-Za-z0-9_-]{16,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16})\b"
)
_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b"
)
# Matches VN (+84 / 0xxxxxxxxx) and international phone formats while avoiding YYYY-MM-DD dates
_VN_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+84|0)(?:[\s.-]?\d){8,10}(?!\d)"
)
_INTL_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?\(\d{3}\)[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)"
)
_UNIX_USER_PATH_RE = re.compile(
    r"/(Users|home)/([^/\s:\"']+)"
)
_WIN_USER_PATH_RE = re.compile(
    r"(?i)([A-Z]:\\Users\\)([^\\\s:\"']+)"
)
_SENSITIVE_FILENAME_RE = re.compile(
    r"(?i)(?<![A-Za-z0-9_])(?:\.env(?:\.[A-Za-z0-9_-]+)?|id_rsa|id_ed25519|"
    r"[A-Za-z0-9_-]*secret[A-Za-z0-9_-]*\.(?:json|ya?ml|toml|pem|key)|credentials\.json)(?![A-Za-z0-9_])"
)

MAX_SANITIZED_TITLE_LENGTH = 500


@dataclass(slots=True)
class SanitizedEventResult:
    """Result of applying Local-First privacy scrubbing to an activity event."""

    is_excluded: bool
    app_name: str
    sanitized_title: str | None
    sanitized_url: str | None
    domain: str | None
    redactions_applied: list[str] = field(default_factory=list)


def is_excluded_app(
    app_name: str,
    window_title: str | None = None,
    custom_excluded_apps: Iterable[str] | None = None,
) -> bool:
    """Return True if the app or private-browsing window must never be recorded."""
    normalized_app = app_name.strip().lower()
    for blocked in DEFAULT_BLACKLISTED_APP_PATTERNS:
        if blocked in normalized_app:
            return True

    if custom_excluded_apps:
        for user_blocked in custom_excluded_apps:
            cleaned = user_blocked.strip().lower()
            if cleaned and cleaned in normalized_app:
                return True

    if window_title:
        normalized_title = window_title.lower()
        for marker in PRIVATE_WINDOW_MARKERS:
            if marker in normalized_title:
                return True

    return False


def sanitize_url(raw_url: str | None) -> tuple[str | None, str | None, list[str]]:
    """Strip sensitive query tokens, fragments, credentials, and PII from a URL.

    Returns `(sanitized_url, normalized_domain, redactions_applied)`.
    """
    if not raw_url or not raw_url.strip():
        return None, None, []

    redactions: list[str] = []
    candidate = raw_url.strip()

    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return "[REDACTED_INVALID_URL]", None, ["invalid_url"]

    scheme = parsed.scheme.lower() if parsed.scheme else ""
    hostname = (parsed.hostname or "").lower()
    domain = hostname[4:] if hostname.startswith("www.") else (hostname or None)

    # Strip user:pass@ credentials from netloc
    if parsed.username or parsed.password:
        redactions.append("url_userinfo_credentials")
    netloc = hostname
    if parsed.port:
        netloc = f"{hostname}:{parsed.port}"

    # Scrub user paths or emails inside URL path
    clean_path = parsed.path
    clean_path, path_redactions = _scrub_text_patterns(clean_path)
    redactions.extend(path_redactions)

    # Filter/mask sensitive query parameters
    clean_query = ""
    if parsed.query:
        safe_pairs: list[tuple[str, str]] = []
        for k, v in parse_qsl(parsed.query, keep_blank_values=True):
            key_lower = k.strip().lower()
            is_sensitive_key = (
                key_lower in SENSITIVE_QUERY_KEYS
                or any(
                    tok in key_lower
                    for tok in ("token", "secret", "password", "apikey", "api_key", "auth", "session")
                )
            )
            if is_sensitive_key:
                safe_pairs.append((k, "[REDACTED_TOKEN]"))
                redactions.append("url_query_secret")
            else:
                scrubbed_val, val_redactions = _scrub_text_patterns(v)
                if val_redactions:
                    redactions.extend(val_redactions)
                safe_pairs.append((k, scrubbed_val))
        clean_query = urlencode(safe_pairs, doseq=True)

    # Always strip URL fragments (e.g., #access_token=... in OAuth implicit redirects)
    if parsed.fragment:
        redactions.append("url_fragment_stripped")

    if scheme == "file":
        domain = None

    rebuilt = urlunsplit((scheme, netloc, clean_path, clean_query, ""))
    return rebuilt, domain, sorted(set(redactions))


def _scrub_text_patterns(text: str) -> tuple[str, list[str]]:
    """Apply regex PII and credential redactions to arbitrary text."""
    redactions: list[str] = []
    result = text

    if _JWT_RE.search(result):
        result = _JWT_RE.sub("[REDACTED_SECRET]", result)
        redactions.append("jwt_token")

    if _API_KEY_PREFIX_RE.search(result):
        result = _API_KEY_PREFIX_RE.sub("[REDACTED_SECRET]", result)
        redactions.append("api_or_bearer_key")

    if _INLINE_SECRET_KV_RE.search(result):
        result = _INLINE_SECRET_KV_RE.sub(
            lambda m: m.group(0).split(m.group(1))[0] + "[REDACTED_SECRET]",
            result,
        )
        redactions.append("inline_secret_param")

    if _EMAIL_RE.search(result):
        result = _EMAIL_RE.sub("[REDACTED_EMAIL]", result)
        redactions.append("email_address")

    if _VN_PHONE_RE.search(result):
        result = _VN_PHONE_RE.sub("[REDACTED_PHONE]", result)
        redactions.append("phone_number")

    if _INTL_PHONE_RE.search(result):
        result = _INTL_PHONE_RE.sub("[REDACTED_PHONE]", result)
        redactions.append("phone_number")

    if _UNIX_USER_PATH_RE.search(result):
        result = _UNIX_USER_PATH_RE.sub(r"/\1/[REDACTED_USER]", result)
        redactions.append("local_user_path")

    if _WIN_USER_PATH_RE.search(result):
        result = _WIN_USER_PATH_RE.sub(r"\1[REDACTED_USER]", result)
        redactions.append("local_user_path")

    if _SENSITIVE_FILENAME_RE.search(result):
        result = _SENSITIVE_FILENAME_RE.sub("[REDACTED_SENSITIVE_FILE]", result)
        redactions.append("sensitive_filename")

    return result, redactions


def sanitize_window_title(raw_title: str | None) -> tuple[str | None, list[str]]:
    """Sanitize a window/tab title before local persistence or backend sync."""
    if raw_title is None:
        return None, []
    stripped = raw_title.strip()
    if not stripped:
        return "", []

    # First sanitize any full URLs embedded directly inside a window title
    redactions: list[str] = []

    def _replace_embedded_url(match: re.Match[str]) -> str:
        clean_u, _, u_redactions = sanitize_url(match.group(0))
        redactions.extend(u_redactions)
        return clean_u or ""

    with_clean_urls = re.sub(r"https?://[^\s\"'<>]+", _replace_embedded_url, stripped)
    scrubbed, text_redactions = _scrub_text_patterns(with_clean_urls)
    redactions.extend(text_redactions)

    if len(scrubbed) > MAX_SANITIZED_TITLE_LENGTH:
        scrubbed = scrubbed[:MAX_SANITIZED_TITLE_LENGTH]
        redactions.append("title_truncated")

    return scrubbed, sorted(set(redactions))


class PrivacySanitizer:
    """Configurable privacy gatekeeper for LifeAnalytics collectors and API."""

    def __init__(self, custom_excluded_apps: Iterable[str] | None = None) -> None:
        self.custom_excluded_apps: tuple[str, ...] = tuple(custom_excluded_apps or ())

    def sanitize_event(
        self,
        app_name: str,
        window_title: str | None = None,
        url: str | None = None,
        extra_excluded_apps: Iterable[str] | None = None,
    ) -> SanitizedEventResult:
        combined_exclusions: list[str] = list(self.custom_excluded_apps)
        if extra_excluded_apps:
            combined_exclusions.extend(extra_excluded_apps)

        if is_excluded_app(
            app_name=app_name,
            window_title=window_title,
            custom_excluded_apps=combined_exclusions,
        ):
            return SanitizedEventResult(
                is_excluded=True,
                app_name="[EXCLUDED_SENSITIVE_APP]",
                sanitized_title=None,
                sanitized_url=None,
                domain=None,
                redactions_applied=["excluded_sensitive_app"],
            )

        clean_title, title_redactions = sanitize_window_title(window_title)
        clean_url, domain, url_redactions = sanitize_url(url)
        all_redactions = sorted(set(title_redactions + url_redactions))

        return SanitizedEventResult(
            is_excluded=False,
            app_name=app_name.strip(),
            sanitized_title=clean_title,
            sanitized_url=clean_url,
            domain=domain,
            redactions_applied=all_redactions,
        )
