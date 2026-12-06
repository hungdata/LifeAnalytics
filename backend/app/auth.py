"""
Multi-user authentication, Google session exchange & Device Token helpers for LifeAnalytics.

Supports:
- Server-to-server BFF calls via `X-API-Key` (`LIFE_API_KEY`) -> `AuthContext(is_admin=True)`.
- Scoped per-user web sessions via `Authorization: Bearer la_sess_...` (HMAC-SHA256 signed).
- Scoped per-user client Device Tokens via `Authorization: Bearer la_dev_...` (or `X-Device-Token`),
  hashed with SHA-256 and stored in `la_device_tokens` (or in-memory when DB is disabled).
- Local dev mode (when neither `LIFE_API_KEY` nor `AUTH_SECRET` is configured).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

_PROCESS_FALLBACK_SECRET = secrets.token_urlsafe(32)
_TOKEN_CACHE_TTL_SEC = 60.0


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    auth_kind: str  # "session" | "device" | "admin" | "local"
    is_admin: bool = False
    email: str = ""
    display_name: str = ""


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _signing_secret() -> bytes:
    secret = (os.getenv("AUTH_SECRET", "").strip() or os.getenv("LIFE_API_KEY", "").strip())
    return (secret or _PROCESS_FALLBACK_SECRET).encode("utf-8")


def is_cloud_auth_enforced() -> bool:
    return bool(os.getenv("LIFE_API_KEY", "").strip() or os.getenv("AUTH_SECRET", "").strip())


def derive_google_user_id(subject: str, email: str = "") -> str:
    seed = (subject or email.strip().lower()).strip()
    if not seed:
        raise ValueError("subject or email is required")
    return "g_" + hashlib.sha256(f"google:{seed}".encode("utf-8")).hexdigest()[:24]


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def issue_session_token(
    *,
    user_id: str,
    email: str = "",
    display_name: str = "",
    ttl_sec: int = 86400,
) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=max(60, int(ttl_sec)))
    payload = {
        "uid": user_id,
        "em": email[:120],
        "nm": display_name[:120],
        "exp": int(exp.timestamp()),
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = _b64url_encode(hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest())
    return f"la_sess_{body}.{sig}", exp.isoformat()


def verify_session_token(token: str) -> AuthContext | None:
    if not token.startswith("la_sess_") or "." not in token:
        return None
    raw = token[len("la_sess_"):]
    body, sig = raw.split(".", 1)
    expected_sig = _b64url_encode(hmac.new(_signing_secret(), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig.encode("ascii"), expected_sig.encode("ascii")):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        uid = str(payload.get("uid", "")).strip()
        if not uid:
            return None
        return AuthContext(
            user_id=uid,
            auth_kind="session",
            is_admin=False,
            email=str(payload.get("em", "")),
            display_name=str(payload.get("nm", "")),
        )
    except Exception:
        return None


def generate_device_token() -> tuple[str, str, str, str]:
    """Return `(raw_token, token_id, token_hash, token_prefix)`."""
    raw = f"la_dev_{secrets.token_urlsafe(24)}"
    token_id = f"dt_{secrets.token_hex(6)}"
    return raw, token_id, hash_token(raw), raw[:14]


class DeviceTokenCache:
    """Short-TTL thread-safe cache for `la_dev_...` lookups to minimize DB round-trips on heartbeats."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[float, dict[str, Any]]] = {}

    def get(self, token_hash: str) -> dict[str, Any] | None:
        now = time.monotonic()
        with self._lock:
            entry = self._items.get(token_hash)
            if not entry:
                return None
            exp, meta = entry
            if now >= exp:
                self._items.pop(token_hash, None)
                return None
            return dict(meta)

    def put(self, token_hash: str, meta: dict[str, Any]) -> None:
        with self._lock:
            if len(self._items) >= 2048:
                self._items.clear()
            self._items[token_hash] = (time.monotonic() + _TOKEN_CACHE_TTL_SEC, dict(meta))

    def invalidate_user(self, user_id: str) -> None:
        with self._lock:
            for th in [k for k, (_, m) in self._items.items() if m.get("user_id") == user_id]:
                self._items.pop(th, None)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


device_token_cache = DeviceTokenCache()


def resolve_effective_user_id(requested_user_id: str | None, auth: AuthContext | None) -> str:
    """Enforce per-user isolation: scoped tokens cannot read or mutate another user's `user_id`."""
    req_uid = (requested_user_id or "").strip()
    if auth is None or auth.is_admin or auth.auth_kind == "local":
        return req_uid or "local_user"
    if not req_uid or req_uid == "local_user" or req_uid == auth.user_id:
        return auth.user_id
    raise HTTPException(status_code=403, detail="Cross-user access denied")


def _pair_cipher_keys(pair_code: str, nonce: bytes) -> tuple[bytes, bytes]:
    master = _signing_secret()
    enc_key = hmac.new(master, b"pair-enc:" + pair_code.encode("utf-8") + b":" + nonce, hashlib.sha256).digest()
    mac_key = hmac.new(master, b"pair-mac:" + pair_code.encode("utf-8") + b":" + nonce, hashlib.sha256).digest()
    return enc_key, mac_key


def wrap_pair_secret(raw_token: str, pair_code: str) -> str:
    """Encrypt & authenticate a freshly issued Device Token for short-lived `la_pair_sessions` storage."""
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = _pair_cipher_keys(pair_code, nonce)
    plain = raw_token.encode("utf-8")
    stream = bytearray()
    counter = 0
    while len(stream) < len(plain):
        stream.extend(hashlib.sha256(enc_key + counter.to_bytes(4, "big")).digest())
        counter += 1
    cipher = bytes(a ^ b for a, b in zip(plain, stream[:len(plain)], strict=True))
    tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    return f"{_b64url_encode(nonce)}.{_b64url_encode(cipher)}.{_b64url_encode(tag)}"


def unwrap_pair_secret(wrapped: str, pair_code: str) -> str:
    """Decrypt & verify a wrapped Device Token from `la_pair_sessions`."""
    parts = wrapped.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid wrapped pair secret")
    nonce = _b64url_decode(parts[0])
    cipher = _b64url_decode(parts[1])
    tag = _b64url_decode(parts[2])
    enc_key, mac_key = _pair_cipher_keys(pair_code, nonce)
    expected_tag = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Corrupted wrapped pair secret")
    stream = bytearray()
    counter = 0
    while len(stream) < len(cipher):
        stream.extend(hashlib.sha256(enc_key + counter.to_bytes(4, "big")).digest())
        counter += 1
    plain = bytes(a ^ b for a, b in zip(cipher, stream[:len(cipher)], strict=True))
    return plain.decode("utf-8")
