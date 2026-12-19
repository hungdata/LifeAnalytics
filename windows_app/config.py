"""
Atomic `%APPDATA%\\LifeAnalytics\\config.json` + `HKCU\\Software\\LifeAnalytics` configuration
for the Windows Native System Tray Application (`LifeAnalytics.exe`).

Resolution precedence for runtime properties:
1. Environment variable overrides (`LIFE_ANALYTICS_*`, plus shared `BACKEND_URL`, `STREAMLIT_DASHBOARD_URL`,
   `LIFE_API_KEY`, `LIFE_DEVICE_TOKEN`, `LIFE_SAFE_RETURN_URL` fallbacks when `LIFE_ANALYTICS_*` is unset
   and no explicit user config overrides them)
2. Persisted `%APPDATA%\\LifeAnalytics\\config.json`
3. Windows Registry `HKCU\\Software\\LifeAnalytics` (synced on save and used as recovery source on `win32`)
4. Production cloud defaults (`https://lifeanalytics-api.onrender.com`, `https://deep-work-time.streamlit.app`).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_BACKEND_URL = "https://lifeanalytics-api.onrender.com"
DEFAULT_DASHBOARD_URL = "https://deep-work-time.streamlit.app"
DEFAULT_SAFE_RETURN_URL = "https://www.google.com"
DEFAULT_USER_ID = "local_user"
APP_BUNDLE_ID = "io.hungdata.LifeAnalytics"
WINDOWS_REGISTRY_SUBKEY = r"Software\LifeAnalytics"

_ALLOWED_URL_SCHEMES = frozenset({"http", "https"})


def _strip_slash(url: str) -> str:
    clean = url.strip()
    while clean.endswith("/"):
        clean = clean[:-1]
    return clean


def is_safe_http_endpoint(raw_url: str) -> bool:
    """Reject non-HTTP(S) schemes (e.g., `file:`, `javascript:`) from deep-link overrides."""
    clean = raw_url.strip()
    if not clean:
        return False
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
        return False
    if parsed.scheme.lower() == "http":
        host = (parsed.hostname or "").lower()
        return host in {"127.0.0.1", "localhost", "::1"} or host.endswith(".local")
    return True


def resolve_default_config_dir(env: dict[str, str] | None = None) -> Path:
    """Resolve `%APPDATA%\\LifeAnalytics` on Windows (or explicit override / XDG fallback on POSIX)."""
    environ = env if env is not None else os.environ
    explicit = environ.get("LIFE_ANALYTICS_CONFIG_DIR", "").strip()
    if explicit:
        return Path(explicit).expanduser()
    appdata = environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / "LifeAnalytics"
    if sys.platform == "win32":
        return Path.home() / "AppData" / "Roaming" / "LifeAnalytics"
    xdg = environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        return Path(xdg) / "LifeAnalytics"
    return Path.home() / ".config" / "LifeAnalytics"


class _Win32ConfigRegistrySync:
    """Zero-UAC `HKCU\\Software\\LifeAnalytics` reader/writer used on real Windows."""

    def read_dict(self, subkey: str = WINDOWS_REGISTRY_SUBKEY) -> dict[str, Any]:
        if sys.platform != "win32":
            return {}
        try:
            import winreg  # type: ignore[import-not-found]

            out: dict[str, Any] = {}
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
                idx = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(key, idx)
                        out[str(name)] = val
                        idx += 1
                    except OSError:
                        break
            return out
        except OSError:
            return {}

    def write_dict(self, values: dict[str, Any], subkey: str = WINDOWS_REGISTRY_SUBKEY) -> None:
        if sys.platform != "win32":
            return
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                subkey,
                0,
                winreg.KEY_WRITE,
            ) as key:
                for k, v in values.items():
                    if isinstance(v, bool):
                        winreg.SetValueEx(key, k, 0, winreg.REG_DWORD, int(v))
                    elif isinstance(v, int):
                        winreg.SetValueEx(key, k, 0, winreg.REG_DWORD, max(0, v))
                    else:
                        winreg.SetValueEx(key, k, 0, winreg.REG_SZ, str(v))
        except OSError:
            return


class InMemoryConfigRegistrySync:
    """Deterministic in-memory `HKCU\\Software\\LifeAnalytics` double for cross-OS unit tests."""

    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = {}

    def read_dict(self, subkey: str = WINDOWS_REGISTRY_SUBKEY) -> dict[str, Any]:
        return dict(self.store.get(subkey, {}))

    def write_dict(self, values: dict[str, Any], subkey: str = WINDOWS_REGISTRY_SUBKEY) -> None:
        bucket = self.store.setdefault(subkey, {})
        for k, v in values.items():
            if isinstance(v, bool):
                bucket[k] = int(v)
            elif isinstance(v, int):
                bucket[k] = max(0, v)
            else:
                bucket[k] = str(v)


def _coerce_int(raw: Any, default: int, minimum: int | None = None, maximum: int | None = None) -> int:
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if minimum is not None:
        val = max(minimum, val)
    if maximum is not None:
        val = min(maximum, val)
    return val


def _coerce_float(raw: Any, default: float, minimum: float | None = None, maximum: float | None = None) -> float:
    try:
        val = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if minimum is not None:
        val = max(minimum, val)
    if maximum is not None:
        val = min(maximum, val)
    return val


def _coerce_bool(raw: Any, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int):
        return raw != 0
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in {"1", "true", "yes", "on"}:
            return True
        if low in {"0", "false", "no", "off"}:
            return False
    return default


@dataclass
class WindowsAppConfig:
    """Thread-safe atomic JSON + HKCU Registry configuration manager for `LifeAnalytics.exe`."""

    config_dir: Path | None = None
    registry_sync: Any = None
    env: dict[str, str] | None = None

    _persisted: dict[str, Any] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.config_dir is None:
            self.config_dir = resolve_default_config_dir(self.env)
        else:
            self.config_dir = Path(self.config_dir)
        if self.registry_sync is None:
            # CLI tests run the real entry point: without this they leave a fake sign-in in the user's HKCU.
            no_registry = self._environ().get("LIFE_ANALYTICS_NO_REGISTRY", "").strip() == "1"
            self.registry_sync = InMemoryConfigRegistrySync() if no_registry else _Win32ConfigRegistrySync()
        self.load()

    @property
    def config_path(self) -> Path:
        assert self.config_dir is not None
        return self.config_dir / "config.json"

    def _environ(self) -> dict[str, str]:
        return self.env if self.env is not None else dict(os.environ)

    def load(self) -> dict[str, Any]:
        """Load persisted JSON config, falling back to `HKCU\\Software\\LifeAnalytics` recovery."""
        reg_data = self.registry_sync.read_dict(WINDOWS_REGISTRY_SUBKEY) if self.registry_sync else {}
        file_data: dict[str, Any] = {}
        path = self.config_path
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    file_data = loaded
            except (OSError, json.JSONDecodeError):
                file_data = {}

        merged: dict[str, Any] = {}
        if isinstance(reg_data, dict):
            merged.update(reg_data)
        merged.update(file_data)
        self._persisted = merged
        return dict(self._persisted)

    def save(self) -> Path:
        """Atomically persist `config.json` (`tmp` -> `fsync` -> `os.replace`) and sync `HKCU`."""
        assert self.config_dir is not None
        self.config_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "backend_url": _strip_slash(str(self._persisted.get("backend_url", "") or "")),
            "dashboard_url": _strip_slash(str(self._persisted.get("dashboard_url", "") or "")),
            "safe_return_url": _strip_slash(str(self._persisted.get("safe_return_url", "") or "")),
            "api_key": str(self._persisted.get("api_key", "") or "").strip(),
            "device_token": str(self._persisted.get("device_token", "") or "").strip(),
            "user_id": str(self._persisted.get("user_id", DEFAULT_USER_ID) or DEFAULT_USER_ID).strip(),
            "user_email": str(self._persisted.get("user_email", "") or "").strip(),
            "user_display_name": str(self._persisted.get("user_display_name", "") or "").strip(),
            "goal_hours": _coerce_float(self._persisted.get("goal_hours", 4.0), 4.0, 0.5, 16.0),
            "focus_minutes": _coerce_int(self._persisted.get("focus_minutes", 30), 30, 5, 240),
            "focus_block_level": _coerce_int(self._persisted.get("focus_block_level", 1), 1, 1, 2),
            "autostart_enabled": _coerce_bool(self._persisted.get("autostart_enabled", False), False),
        }
        self._persisted = dict(payload)

        serialized = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".config.",
            suffix=".tmp",
            dir=str(self.config_dir),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            if sys.platform != "win32":
                try:
                    os.chmod(tmp_path, 0o600)
                except OSError:
                    pass
            os.replace(tmp_path, self.config_path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

        if self.registry_sync is not None:
            self.registry_sync.write_dict(payload, WINDOWS_REGISTRY_SUBKEY)
        return self.config_path

    def update(self, **kwargs: Any) -> Path:
        """Update one or more persisted configuration fields and atomically save."""
        for key, value in kwargs.items():
            if value is None:
                self._persisted.pop(key, None)
            else:
                self._persisted[key] = value
        return self.save()

    def clear_auth(self) -> Path:
        """Sign out and clear persisted device/API tokens and account profile."""
        for key in ("api_key", "device_token", "user_email", "user_display_name"):
            self._persisted[key] = ""
        self._persisted["user_id"] = DEFAULT_USER_ID
        return self.save()

    def _resolve_str(
        self,
        persisted_key: str,
        primary_env: str,
        fallback: str,
        secondary_env: str = "",
    ) -> str:
        environ = self._environ()
        env_primary = environ.get(primary_env, "").strip()
        if env_primary:
            return env_primary
        persisted_val = str(self._persisted.get(persisted_key, "") or "").strip()
        if persisted_val:
            return persisted_val
        if secondary_env:
            env_secondary = environ.get(secondary_env, "").strip()
            if env_secondary:
                return env_secondary
        return fallback

    @property
    def backend_url(self) -> str:
        return _strip_slash(
            self._resolve_str(
                "backend_url",
                "LIFE_ANALYTICS_BACKEND_URL",
                DEFAULT_BACKEND_URL,
                secondary_env="BACKEND_URL",
            )
        )

    @property
    def dashboard_url(self) -> str:
        return _strip_slash(
            self._resolve_str(
                "dashboard_url",
                "LIFE_ANALYTICS_DASHBOARD_URL",
                DEFAULT_DASHBOARD_URL,
                secondary_env="STREAMLIT_DASHBOARD_URL",
            )
        )

    @property
    def dashboard_host(self) -> str:
        return (urlparse(self.dashboard_url).hostname or "").lower()

    @property
    def safe_return_url(self) -> str:
        return _strip_slash(
            self._resolve_str(
                "safe_return_url",
                "LIFE_ANALYTICS_SAFE_RETURN_URL",
                DEFAULT_SAFE_RETURN_URL,
                secondary_env="LIFE_SAFE_RETURN_URL",
            )
        )

    @property
    def safe_return_host(self) -> str:
        host = (urlparse(self.safe_return_url).hostname or "google.com").lower()
        return host[4:] if host.startswith("www.") else host

    @property
    def api_key(self) -> str:
        return self._resolve_str(
            "api_key",
            "LIFE_ANALYTICS_API_KEY",
            "",
            secondary_env="LIFE_API_KEY",
        )

    @property
    def device_token(self) -> str:
        return self._resolve_str(
            "device_token",
            "LIFE_ANALYTICS_DEVICE_TOKEN",
            "",
            secondary_env="LIFE_DEVICE_TOKEN",
        )

    @property
    def user_id(self) -> str:
        return self._resolve_str(
            "user_id",
            "LIFE_ANALYTICS_USER_ID",
            DEFAULT_USER_ID,
            secondary_env="LIFE_USER_ID",
        )

    @property
    def user_email(self) -> str:
        return self._resolve_str(
            "user_email",
            "LIFE_ANALYTICS_USER_EMAIL",
            "",
            secondary_env="LIFE_USER_EMAIL",
        )

    @property
    def user_display_name(self) -> str:
        return self._resolve_str(
            "user_display_name",
            "LIFE_ANALYTICS_USER_NAME",
            "",
            secondary_env="LIFE_USER_NAME",
        )

    @property
    def goal_hours(self) -> float:
        environ = self._environ()
        if environ.get("LIFE_ANALYTICS_GOAL_HOURS", "").strip():
            return _coerce_float(environ["LIFE_ANALYTICS_GOAL_HOURS"], 4.0, 0.5, 16.0)
        return _coerce_float(self._persisted.get("goal_hours", 4.0), 4.0, 0.5, 16.0)

    @property
    def focus_minutes(self) -> int:
        environ = self._environ()
        if environ.get("LIFE_ANALYTICS_FOCUS_MINUTES", "").strip():
            return _coerce_int(environ["LIFE_ANALYTICS_FOCUS_MINUTES"], 30, 5, 240)
        return _coerce_int(self._persisted.get("focus_minutes", 30), 30, 5, 240)

    @property
    def focus_block_level(self) -> int:
        environ = self._environ()
        if environ.get("LIFE_ANALYTICS_FOCUS_BLOCK_LEVEL", "").strip():
            return _coerce_int(environ["LIFE_ANALYTICS_FOCUS_BLOCK_LEVEL"], 1, 1, 2)
        return _coerce_int(self._persisted.get("focus_block_level", 1), 1, 1, 2)

    @property
    def autostart_enabled(self) -> bool:
        environ = self._environ()
        if environ.get("LIFE_ANALYTICS_AUTOSTART", "").strip():
            return _coerce_bool(environ["LIFE_ANALYTICS_AUTOSTART"], False)
        return _coerce_bool(self._persisted.get("autostart_enabled", False), False)

    @property
    def effective_token(self) -> str:
        return self.device_token or self.api_key

    @property
    def is_paired(self) -> bool:
        return bool(self.device_token or self.api_key)

    def auth_headers(self) -> dict[str, str]:
        """Build `Authorization: Bearer la_dev_...` or `X-API-Key` headers matching `LifeConfig.authorize`."""
        token = self.effective_token
        if not token:
            return {}
        if token.startswith(("la_dev_", "la_sess_")):
            return {"Authorization": f"Bearer {token}"}
        return {"X-API-Key": token}
