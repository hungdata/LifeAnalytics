"""
Cross-Platform & Native Windows 10/11 Desktop Telemetry Collector (`win32_telemetry`).

Implements Contract A for LifeAnalytics Windows Scale-Up using zero external
dependencies (pure Python stdlib + guarded `ctypes` Win32 / COM / UI Automation /
WASAPI / `version.dll` / `winreg` bindings on `sys.platform == "win32"`):

1. 24-Browser Windows Registry (16 Chromium + 8 Gecko/Independent browsers).
2. Foreground window HWND, title, PID, and `EnumChildWindows` UWP `CoreWindow`
   unwrapping when hosted behind `ApplicationFrameHost.exe`.
3. Process image path (`QueryFullProcessImageNameW`), `version.dll`
   `FileDescription` & `CompanyName` metadata caching, and Registry publisher hints.
4. Hardware HID idle (`GetLastInputInfo` + 64-bit `GetTickCount64` rollover-safe math)
   plus Workstation Lock detection (`OpenInputDesktop` / `LockApp.exe` / `LogonUI.exe`
   enforcing `is_locked=True` and `idle_seconds >= 120.0`).
5. System audio playback detection (`is_audible`) via Windows Core Audio WASAPI COM
   (`IMMDeviceEnumerator::GetDefaultAudioEndpoint` -> `IAudioMeterInformation::GetPeakValue > 0.0005`).
6. Extension-free Browser URL & Domain extraction across all 24 browsers via
   Windows UI Automation COM (`IUIAutomation` toolbar address-bar walker cached by
   `(hwnd, window_title)`), `normalize_omnibox_url`, and
   `infer_windows_browser_context_from_title` (handling Edge `\\u200b` zero-width space,
   multi-tab suffixes, Google/Bing/DuckDuckGo search exemptions, and `deep-work-time`
   FocusTime Shield exemptions).
7. Native Layer-1 distraction controls: `redirect_windows_browser_tab` &
   `minimize_windows_window`, plus `classify_windows_exe_category`.
"""

from __future__ import annotations

import ctypes
import ntpath
import os
import re
import subprocess
import sys
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any
from urllib.parse import quote, urlparse

if sys.platform == "win32":
    from ctypes import wintypes
    import winreg
else:
    wintypes = None  # type: ignore[assignment]
    winreg = None  # type: ignore[assignment]


# =============================================================================
# 1. 24-Browser Windows Executable Registry (Contract A)
# =============================================================================

WINDOWS_CHROMIUM_BROWSERS: frozenset[str] = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "brave.exe",
        "vivaldi.exe",
        "opera.exe",
        "opera_gx.exe",
        "arc.exe",
        "chromium.exe",
        "browser.exe",
        "whale.exe",
        "thorium.exe",
        "centbrowser.exe",
        "iridium.exe",
        "maxthon.exe",
        "sidekick.exe",
        "comet.exe",
    }
)

WINDOWS_GECKO_AND_OTHER_BROWSERS: frozenset[str] = frozenset(
    {
        "firefox.exe",
        "zen.exe",
        "waterfox.exe",
        "librewolf.exe",
        "floorp.exe",
        "palemoon.exe",
        "seamonkey.exe",
        "duckduckgo.exe",
    }
)

ALL_WINDOWS_BROWSER_EXES: frozenset[str] = (
    WINDOWS_CHROMIUM_BROWSERS | WINDOWS_GECKO_AND_OTHER_BROWSERS
)

LOCK_SCREEN_EXES: frozenset[str] = frozenset({"lockapp.exe", "logonui.exe"})

WASAPI_AUDIBLE_PEAK_THRESHOLD: float = 0.0005
LOCKED_MIN_IDLE_SECONDS: float = 120.0

WINDOWS_KNOWN_DISPLAY_NAMES: dict[str, str] = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "brave.exe": "Brave",
    "vivaldi.exe": "Vivaldi",
    "opera.exe": "Opera",
    "opera_gx.exe": "Opera GX",
    "arc.exe": "Arc",
    "chromium.exe": "Chromium",
    "browser.exe": "Yandex Browser",
    "whale.exe": "Naver Whale",
    "thorium.exe": "Thorium",
    "centbrowser.exe": "Cent Browser",
    "iridium.exe": "Iridium",
    "maxthon.exe": "Maxthon",
    "sidekick.exe": "Sidekick",
    "comet.exe": "Comet",
    "firefox.exe": "Mozilla Firefox",
    "zen.exe": "Zen Browser",
    "waterfox.exe": "Waterfox",
    "librewolf.exe": "LibreWolf",
    "floorp.exe": "Floorp",
    "palemoon.exe": "Pale Moon",
    "seamonkey.exe": "SeaMonkey",
    "duckduckgo.exe": "DuckDuckGo",
    "code.exe": "Visual Studio Code",
    "code - insiders.exe": "Visual Studio Code Insiders",
    "cursor.exe": "Cursor",
    "windsurf.exe": "Windsurf",
    "devenv.exe": "Visual Studio",
    "idea64.exe": "IntelliJ IDEA",
    "pycharm64.exe": "PyCharm",
    "webstorm64.exe": "WebStorm",
    "clion64.exe": "CLion",
    "goland64.exe": "GoLand",
    "rider64.exe": "JetBrains Rider",
    "rustrover64.exe": "RustRover",
    "datagrip64.exe": "DataGrip",
    "studio64.exe": "Android Studio",
    "windowsterminal.exe": "Windows Terminal",
    "wt.exe": "Windows Terminal",
    "pwsh.exe": "PowerShell",
    "powershell.exe": "Windows PowerShell",
    "cmd.exe": "Command Prompt",
    "wsl.exe": "WSL",
    "ssms.exe": "SQL Server Management Studio",
    "postman.exe": "Postman",
    "docker desktop.exe": "Docker Desktop",
    "winword.exe": "Microsoft Word",
    "excel.exe": "Microsoft Excel",
    "powerpnt.exe": "Microsoft PowerPoint",
    "onenote.exe": "Microsoft OneNote",
    "outlook.exe": "Microsoft Outlook",
    "olk.exe": "Microsoft Outlook",
    "notion.exe": "Notion",
    "obsidian.exe": "Obsidian",
    "ms-teams.exe": "Microsoft Teams",
    "teams.exe": "Microsoft Teams",
    "msteams.exe": "Microsoft Teams",
    "slack.exe": "Slack",
    "discord.exe": "Discord",
    "zalo.exe": "Zalo",
    "telegram.exe": "Telegram",
    "zoom.exe": "Zoom",
    "explorer.exe": "File Explorer",
    "lockapp.exe": "Windows Lock Screen",
    "logonui.exe": "Windows Sign-in Screen",
}


# =============================================================================
# 2. Contract A Dataclass
# =============================================================================


@dataclass
class WindowsWindowObservation:
    """Single real-time Windows 10/11 desktop telemetry observation (Contract A)."""

    hwnd: int = 0
    pid: int = 0
    app_name: str = ""
    exe_name: str = ""
    exe_path: str = ""
    app_category: str = ""
    window_title: str = ""
    domain: str = ""
    url: str = ""
    idle_seconds: float = 0.0
    is_audible: bool = False
    is_locked: bool = False
    uia_available: bool = False
    automation_status: str = "unknown"
    timestamp: str = ""


# =============================================================================
# 3. Omnibox URL Normalization & Browser Title Context Inference
# =============================================================================

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]")
_INTERNAL_WHITESPACE_RE = re.compile(r"\s")
_IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
_VALID_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

_NON_WEB_SCHEMES: frozenset[str] = frozenset(
    {
        "about",
        "chrome",
        "chrome-extension",
        "edge",
        "brave",
        "vivaldi",
        "opera",
        "arc",
        "moz-extension",
        "resource",
        "view-source",
        "devtools",
        "file",
        "javascript",
        "data",
        "mailto",
    }
)

# Ordered browser window title suffixes (zero-width chars stripped prior to matching).
_BROWSER_TITLE_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Microsoft Edge multi-tab + profile + audio/memory annotations
    re.compile(
        r"(?:\s+(?:and|và)\s+\d+\s+(?:more\s+pages?|trang\s+khác))?"
        r"(?:\s+-\s+(?:Audio\s+playing|Đang\s+phát\s+âm\s+thanh|Memory\s+usage[^\n-]*))?"
        r"(?:\s+-\s+(?:Personal|Work|Cá\s+nhân|Công\s+việc|\[?InPrivate\]?|Guest|Profile\s+\d+))?"
        r"\s+[-—]\s+Microsoft\s+Edge.*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:\s+-\s+(?:Audio\s+playing|Incognito|Ẩn\s+danh|Guest|Memory\s+usage[^\n-]*))*"
        r"\s+[-—]\s+Google\s+Chrome.*$",
        re.IGNORECASE,
    ),
    re.compile(r"\s+[-—]\s+Mozilla\s+Firefox(?:\s+\(Private\s+Browsing\))?.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Zen(?:\s+Browser)?.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Brave.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Arc.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Vivaldi.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Opera(?:\s+GX)?.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Yandex(?:\s+Browser)?.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Naver\s+Whale.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Whale.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Thorium.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Cent\s*Browser.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Iridium.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Maxthon.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Sidekick.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Comet.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Waterfox.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+LibreWolf.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Floorp.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Pale\s+Moon.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+SeaMonkey.*$", re.IGNORECASE),
    re.compile(r"\s+[-—]\s+Chromium.*$", re.IGNORECASE),
)

# Edge trailing multi-tab count that might remain if browser name was truncated
_EDGE_MORE_PAGES_RE = re.compile(
    r"\s+(?:and|và)\s+\d+\s+(?:more\s+pages?|trang\s+khác)\s*$",
    re.IGNORECASE,
)


def _is_plausible_hostname(host: str) -> bool:
    if not host:
        return False
    if host == "localhost" or _IPV4_RE.match(host):
        return True
    if "." not in host:
        return False
    labels = host.split(".")
    if any(not _VALID_HOST_LABEL_RE.match(lbl) for lbl in labels):
        return False
    tld = labels[-1]
    return len(tld) >= 2 and (tld.isalpha() or tld.startswith("xn--"))


def normalize_omnibox_url(raw_value: str) -> tuple[str, str]:
    """
    Normalize a raw browser Omnibox / address-bar value into `(clean_domain, normalized_https_url)`.

    Handles scheme-less Omnibox values like `"github.com/hungdata/LifeAnalytics"` while
    safely ignoring search queries containing whitespace or internal `chrome://` / `edge://` pages.
    """
    cleaned = _ZERO_WIDTH_RE.sub("", (raw_value or "")).strip()
    if not cleaned or _INTERNAL_WHITESPACE_RE.search(cleaned):
        return "", ""

    lower = cleaned.lower()
    if "://" in lower:
        scheme = lower.split("://", 1)[0]
        if scheme in _NON_WEB_SCHEMES or scheme not in {"http", "https"}:
            return "", ""
        candidate_url = cleaned
    else:
        if ":" in lower:
            prefix = lower.split(":", 1)[0]
            if prefix in _NON_WEB_SCHEMES:
                return "", ""
        host_preview = lower.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        host_only = host_preview.split(":", 1)[0]
        default_scheme = (
            "http" if (host_only == "localhost" or _IPV4_RE.match(host_only)) else "https"
        )
        candidate_url = f"{default_scheme}://{cleaned}"

    try:
        parsed = urlparse(candidate_url)
    except ValueError:
        return "", ""

    host = (parsed.hostname or "").lower().strip(".")
    if not _is_plausible_hostname(host):
        return "", ""

    clean_domain = host.removeprefix("www.")
    if not clean_domain:
        return "", ""
    return clean_domain, candidate_url


def infer_windows_browser_context_from_title(
    raw_title: str,
    dashboard_host: str = "deep-work-time.streamlit.app",
) -> tuple[str, str]:
    """
    Strip Windows browser suffixes (including Edge `\\u200b` zero-width space and multi-tab tags)
    and infer `(clean_title, inferred_domain)` with FocusTime Shield & Search Engine exemptions.
    """
    if not raw_title:
        return "", ""

    title = _ZERO_WIDTH_RE.sub("", raw_title).strip()
    if not title:
        return "", ""

    # DuckDuckGo browser suffix vs DuckDuckGo search title:
    # Strip trailing " - DuckDuckGo Browser" or double suffix "... at DuckDuckGo - DuckDuckGo"
    title = re.sub(r"\s+[-—]\s+DuckDuckGo\s+Browser.*$", "", title, flags=re.IGNORECASE)
    if re.search(r"(?:at|[-—])\s+DuckDuckGo\s+[-—]\s+DuckDuckGo$", title, flags=re.IGNORECASE):
        title = re.sub(r"\s+[-—]\s+DuckDuckGo$", "", title, flags=re.IGNORECASE)

    for pattern in _BROWSER_TITLE_SUFFIX_PATTERNS:
        title = pattern.sub("", title)

    title = _EDGE_MORE_PAGES_RE.sub("", title).strip()
    lower = title.lower()

    dash_clean = (dashboard_host or "deep-work-time.streamlit.app").strip()
    if "://" in dash_clean:
        dash_clean = (urlparse(dash_clean).netloc or "deep-work-time.streamlit.app").strip()
    dash_clean = dash_clean.strip("/") or "deep-work-time.streamlit.app"

    # 1. Highest-priority exemption: FocusTime / Hyper-Focus Shield page itself
    shield_markers = (
        "deep-work-time",
        "hyper focus",
        "focustime_blocked",
        "đã giữ nhịp",
        "đã giữ mạch",
        "quay về phiên học",
    )
    if any(m in lower for m in shield_markers):
        return title, dash_clean

    # 2. Search engine query exemptions (checked BEFORE social/video sites so searching
    #    e.g. "facebook oauth docs - Google Search" or "youtube api - Bing" stays exempt)
    google_search_markers = (
        "- google search",
        "— google search",
        "- tìm trên google",
        "- tìm kiếm trên google",
        "google search",
    )
    if any(m in lower for m in google_search_markers) or lower.endswith("- google"):
        return title, "google.com"

    bing_search_markers = (
        "- search - bing",
        "- tìm kiếm - bing",
        " - bing",
        " — bing",
        "microsoft bing",
    )
    if any(m in lower for m in bing_search_markers) or lower == "bing":
        return title, "bing.com"

    ddg_search_markers = (
        " at duckduckgo",
        " - duckduckgo",
        " — duckduckgo",
        "duckduckgo search",
    )
    if any(m in lower for m in ddg_search_markers):
        return title, "duckduckgo.com"
    if re.search(r"\s+[-—]\s+DuckDuckGo$", title, flags=re.IGNORECASE):
        stripped_ddg = re.sub(r"\s+[-—]\s+DuckDuckGo$", "", title, flags=re.IGNORECASE).strip()
        return stripped_ddg or title, "duckduckgo.com"

    # 3. Curated domain hints (aligned with macos_app + Windows web workspaces)
    domain_hints: tuple[tuple[tuple[str, ...], str], ...] = (
        (("github", "pull request", "issues ·"), "github.com"),
        (("lifeanalytics",), "localhost:8501"),
        (("google docs", "google tài liệu", "google sheets", "google trang tính"), "docs.google.com"),
        (("youtube shorts", "#shorts"), "youtube.com/shorts"),
        (("- youtube", "youtube"), "youtube.com"),
        (("gitlab",), "gitlab.com"),
        (("microsoft learn", "learn.microsoft.com"), "learn.microsoft.com"),
        (("chatgpt",), "chatgpt.com"),
        (("claude",), "claude.ai"),
        (("coursera",), "coursera.org"),
        (("udemy",), "udemy.com"),
        (("edx",), "edx.org"),
        (("quizlet",), "quizlet.com"),
        (("leetcode",), "leetcode.com"),
        (("kaggle",), "kaggle.com"),
        (("stack overflow", "stackoverflow"), "stackoverflow.com"),
        (("facebook",), "facebook.com"),
        (("messenger",), "messenger.com"),
        (("tiktok",), "tiktok.com"),
        (("instagram",), "instagram.com"),
        (("threads",), "threads.net"),
        (("twitch",), "twitch.tv"),
        (("bilibili",), "bilibili.com"),
        (("chess.com", "play chess"), "chess.com"),
        (("lichess",), "lichess.org"),
        (("netflix",), "netflix.com"),
        (("reddit",), "reddit.com"),
        (("discord",), "discord.com"),
        (("whatsapp",), "web.whatsapp.com"),
        (("telegram",), "web.telegram.org"),
        (("zalo",), "chat.zalo.me"),
    )
    for markers, domain in domain_hints:
        if any(marker in lower for marker in markers):
            return title, domain

    return title, ""


# =============================================================================
# 4. Windows Application Category Classifier (Games / Dev / Comms / Office)
# =============================================================================

_WINDOWS_GAME_EXES: frozenset[str] = frozenset(
    {
        "steam.exe",
        "steamwebhelper.exe",
        "epicgameslauncher.exe",
        "riotclientservices.exe",
        "riotclientux.exe",
        "riotclientcrashhandler.exe",
        "battle.net.exe",
        "galaxyclient.exe",
        "ubisoftconnect.exe",
        "upc.exe",
        "eadesktop.exe",
        "xboxpcapp.exe",
        "playnite.desktopapp.exe",
        "leagueclient.exe",
        "leagueclientux.exe",
        "league of legends.exe",
        "valorant.exe",
        "valorant-win64-shipping.exe",
        "cs2.exe",
        "csgo.exe",
        "dota2.exe",
        "robloxplayerbeta.exe",
        "minecraft.windows.exe",
        "genshinimpact.exe",
        "yuanshen.exe",
        "starrail.exe",
        "zenlesszonezero.exe",
        "fortniteclient-win64-shipping.exe",
        "overwatch.exe",
        "apexlegends.exe",
        "r5apex.exe",
        "eldenring.exe",
        "cyberpunk2077.exe",
        "baldursgate3.exe",
        "bg3.exe",
        "bg3_dx11.exe",
        "gta5.exe",
        "playgtav.exe",
        "rdr2.exe",
        "tslgame.exe",
        "hearthstone.exe",
        "wow.exe",
        "diablo iv.exe",
        "helldivers2.exe",
        "palworld-win64-shipping.exe",
    }
)

_WINDOWS_GAME_PATH_MARKERS: tuple[str, ...] = (
    "/steam/steamapps/",
    "/steamapps/common/",
    "/program files (x86)/steam/",
    "/program files/steam/",
    "/epic games/",
    "/epicgames/",
    "/riot games/",
    "/riotgames/",
    "/battle.net/",
    "/xboxgames/",
    "/modifiablewindowsapps/",
    "/gog galaxy/games/",
    "/gog.com/",
    "/ubisoft game launcher/",
    "/ea games/",
    "/origin games/",
    "/hoyoverse/",
    "/mihoyo/",
    "/.minecraft/",
)

_WINDOWS_GAME_PUBLISHERS: tuple[str, ...] = (
    "valve",
    "riot games",
    "epic games",
    "blizzard entertainment",
    "ubisoft",
    "electronic arts",
    "rockstar games",
    "cognosphere",
    "hoyoverse",
    "mihoyo",
    "roblox",
    "mojang",
    "cd projekt",
    "larian studios",
    "fromsoftware",
)

_WINDOWS_DEV_EXES: frozenset[str] = frozenset(
    {
        "code.exe",
        "code - insiders.exe",
        "cursor.exe",
        "windsurf.exe",
        "vscodium.exe",
        "positron.exe",
        "zed.exe",
        "devenv.exe",
        "msbuild.exe",
        "idea64.exe",
        "idea.exe",
        "pycharm64.exe",
        "pycharm.exe",
        "webstorm64.exe",
        "clion64.exe",
        "goland64.exe",
        "rider64.exe",
        "rustrover64.exe",
        "phpstorm64.exe",
        "rubymine64.exe",
        "datagrip64.exe",
        "aqua64.exe",
        "studio64.exe",
        "fleet.exe",
        "sublime_text.exe",
        "notepad++.exe",
        "nvim.exe",
        "vim.exe",
        "neovide.exe",
        "windowsterminal.exe",
        "wt.exe",
        "openconsole.exe",
        "pwsh.exe",
        "powershell.exe",
        "powershell_ise.exe",
        "cmd.exe",
        "wsl.exe",
        "wslhost.exe",
        "bash.exe",
        "mintty.exe",
        "alacritty.exe",
        "wezterm-gui.exe",
        "warp.exe",
        "hyper.exe",
        "conemu64.exe",
        "putty.exe",
        "tabby.exe",
        "docker desktop.exe",
        "docker.exe",
        "postman.exe",
        "insomnia.exe",
        "bruno.exe",
        "ssms.exe",
        "azuredatastudio.exe",
        "dbeaver.exe",
        "pgadmin4.exe",
        "tableplus.exe",
        "mongodbcompass.exe",
        "githubdesktop.exe",
        "gitkraken.exe",
        "sourcetree.exe",
        "wireshark.exe",
        "fiddler.exe",
        "linqpad8.exe",
        "winscp.exe",
    }
)

_WINDOWS_DEV_PATH_MARKERS: tuple[str, ...] = (
    "/microsoft vs code/",
    "/microsoft visual studio/",
    "/jetbrains/",
    "/programs/cursor/",
    "/programs/windsurf/",
    "/docker/docker/",
    "/postman/",
    "/microsoft sql server management studio",
)

_WINDOWS_COMM_EXES: frozenset[str] = frozenset(
    {
        "ms-teams.exe",
        "teams.exe",
        "msteams.exe",
        "slack.exe",
        "discord.exe",
        "discordptb.exe",
        "discordcanary.exe",
        "zalo.exe",
        "zalopc.exe",
        "telegram.exe",
        "unigram.exe",
        "zoom.exe",
        "whatsapp.exe",
        "messenger.exe",
        "signal.exe",
        "viber.exe",
        "skype.exe",
        "line.exe",
        "wechat.exe",
        "webex.exe",
        "ciscocollabhost.exe",
        "lark.exe",
        "feishu.exe",
        "mattermost.exe",
    }
)

_WINDOWS_PRODUCTIVITY_EXES: frozenset[str] = frozenset(
    {
        "winword.exe",
        "excel.exe",
        "powerpnt.exe",
        "onenote.exe",
        "onenotem.exe",
        "outlook.exe",
        "olk.exe",
        "msaccess.exe",
        "mspub.exe",
        "visio.exe",
        "winproj.exe",
        "notion.exe",
        "obsidian.exe",
        "logseq.exe",
        "anki.exe",
        "acrobat.exe",
        "acrord32.exe",
        "foxitpdfreader.exe",
        "sumatrapdf.exe",
        "libreoffice.exe",
        "soffice.bin",
        "soffice.exe",
        "wps.exe",
        "figma.exe",
        "linear.exe",
        "todoist.exe",
        "ticktick.exe",
        "evernote.exe",
        "xmind.exe",
        "typora.exe",
        "zotero.exe",
    }
)


def _basename_lower(path_or_name: str) -> str:
    raw = (path_or_name or "").strip()
    if not raw:
        return ""
    return ntpath.basename(raw.replace("/", "\\")).lower()


def classify_windows_exe_category(
    exe_name: str,
    exe_path: str = "",
    publisher: str = "",
) -> str:
    """
    Classify a Windows executable into a canonical `windows.category.*` taxonomy hint:
      - `"windows.category.games"`
      - `"windows.category.developer"`
      - `"windows.category.communication"`
      - `"windows.category.productivity"`
      - `""` (browsers, OS shell, or uncategorized processes)
    """
    exe_low = _basename_lower(exe_name) or _basename_lower(exe_path)
    if not exe_low or exe_low in ALL_WINDOWS_BROWSER_EXES:
        return ""

    norm_path = (exe_path or "").strip().replace("\\", "/").lower()
    norm_pub = (publisher or "").strip().lower()

    if (
        exe_low in _WINDOWS_GAME_EXES
        or exe_low.endswith("-win64-shipping.exe")
        or any(marker in norm_path for marker in _WINDOWS_GAME_PATH_MARKERS)
        or (norm_pub and any(pub in norm_pub for pub in _WINDOWS_GAME_PUBLISHERS))
    ):
        return "windows.category.games"

    if (
        exe_low in _WINDOWS_DEV_EXES
        or any(marker in norm_path for marker in _WINDOWS_DEV_PATH_MARKERS)
        or "jetbrains" in norm_pub
    ):
        return "windows.category.developer"

    if exe_low in _WINDOWS_COMM_EXES:
        return "windows.category.communication"

    if exe_low in _WINDOWS_PRODUCTIVITY_EXES:
        return "windows.category.productivity"

    return ""


# =============================================================================
# 5. Rollover-Safe 64-Bit Hardware Idle Arithmetic
# =============================================================================


def compute_idle_seconds_from_ticks(last_input_tick_ms: int, current_tick64_ms: int) -> float:
    """
    Compute hardware idle seconds from Win32 `LASTINPUTINFO.dwTime` (32-bit unsigned DWORD)
    and `GetTickCount64()` (64-bit unsigned ULONGLONG), handling the 49.7-day 32-bit wraparound
    as well as full 64-bit ticks injected in unit tests.
    """
    if current_tick64_ms <= 0 or last_input_tick_ms < 0:
        return 0.0

    if last_input_tick_ms > 0xFFFFFFFF:
        elapsed_ms = max(0, current_tick64_ms - last_input_tick_ms)
    elif current_tick64_ms <= 0xFFFFFFFF:
        elapsed_ms = max(0, current_tick64_ms - last_input_tick_ms)
    else:
        high64 = current_tick64_ms & ~0xFFFFFFFF
        reconstructed = high64 | (last_input_tick_ms & 0xFFFFFFFF)
        if reconstructed > current_tick64_ms:
            reconstructed -= 0x100000000
        elapsed_ms = max(0, current_tick64_ms - reconstructed)

    return round(elapsed_ms / 1000.0, 2)


# =============================================================================
# 6. Native Win32 / COM / WASAPI / UI Automation Implementation (`win32` only)
# =============================================================================

_UIA_ADDRESS_CACHE: OrderedDict[tuple[int, int, str], tuple[str, float]] = OrderedDict()
_UIA_CACHE_MAX_SIZE = 128
# A tab title does not identify its URL: right after a redirect the tab is still titled "Facebook" while
# the address bar shows the shield page, so without an expiry every later Facebook tab passed as the shield.
_UIA_CACHE_TTL_SEC = 1.0
_REDIRECT_COOLDOWN_BY_TARGET: dict[str, float] = {}
_STRATEGY2_COOLDOWN_BY_TARGET: dict[tuple[int, str], float] = {}
_PENDING_REDIRECT_BY_HWND: dict[tuple[int, int], tuple[str, float, int]] = {}
_REDIRECT_NAV_GRACE_SEC = 4.0
_REDIRECT_STALE_TTL_SEC = 60.0
_SHIELD_NAV_TITLE_MARKERS: tuple[str, ...] = (
    "deep-work-time",
    "hyper focus",
    "focustime_blocked",
    "đã giữ nhịp",
    "đã giữ mạch",
    "quay về phiên học",
    "lifeanalytics",
    "streamlit",
)
_URL_WORD_RE = re.compile(r"\burl\b")


def clear_uia_address_cache() -> None:
    """Clear the `(adapter_id, hwnd, window_title)` UIA address-bar lookup cache & pending redirect state."""
    _UIA_ADDRESS_CACHE.clear()
    _PENDING_REDIRECT_BY_HWND.clear()
    _STRATEGY2_COOLDOWN_BY_TARGET.clear()
    _REDIRECT_COOLDOWN_BY_TARGET.clear()


def _prune_pending_redirects(now_mono: float) -> None:
    stale = [
        k
        for k, (_url, ts, _attempt) in _PENDING_REDIRECT_BY_HWND.items()
        if (now_mono - ts) > _REDIRECT_STALE_TTL_SEC
    ]
    for k in stale:
        _PENDING_REDIRECT_BY_HWND.pop(k, None)


def _get_pending_redirect_attempt(
    adapter_id: int,
    hwnd: int,
    *,
    now_mono: float | None = None,
) -> tuple[str, float, int] | None:
    if hwnd <= 0:
        return None
    now = time.monotonic() if now_mono is None else float(now_mono)
    _prune_pending_redirects(now)
    return _PENDING_REDIRECT_BY_HWND.get((adapter_id, hwnd))


def _mark_pending_redirect(
    adapter_id: int,
    hwnd: int,
    shield_url: str,
    *,
    attempt: int | None = None,
    now_mono: float | None = None,
) -> int:
    if hwnd <= 0:
        return 0
    now = time.monotonic() if now_mono is None else float(now_mono)
    _prune_pending_redirects(now)
    prev = _PENDING_REDIRECT_BY_HWND.get((adapter_id, hwnd))
    next_attempt = int(attempt) if attempt is not None else ((prev[2] + 1) if prev else 1)
    _PENDING_REDIRECT_BY_HWND[(adapter_id, hwnd)] = (shield_url, now, max(1, next_attempt))
    return max(1, next_attempt)


def _clear_pending_redirect(adapter_id: int, hwnd: int) -> None:
    if hwnd <= 0:
        return
    _PENDING_REDIRECT_BY_HWND.pop((adapter_id, hwnd), None)


def _build_key_lparam(scan_code: int, *, is_keyup: bool = False) -> int:
    """Build a Win32 `WM_KEYDOWN`/`WM_CHAR`/`WM_KEYUP` `lParam` with hardware scan code & flags."""
    lparam = 1 | ((int(scan_code) & 0xFF) << 16)
    if is_keyup:
        lparam |= (1 << 30) | (1 << 31)
    return lparam


def _is_shield_nav_pending_or_loaded(
    adapter_id: int,
    hwnd: int,
    raw_url: str,
    raw_title: str,
    *,
    dashboard_host: str = "deep-work-time.streamlit.app",
    now_mono: float | None = None,
) -> bool:
    """
    Return `True` only when `raw_url` has `focustime_blocked=1` AND either:
    - the window title confirms the FocusTime Shield / safe dashboard / loading page, OR
    - we actively dispatched a redirect on `(adapter_id, hwnd)` within `_REDIRECT_NAV_GRACE_SEC`.

    Prevents an unsubmitted `focustime_blocked=1` string left inside the omnibox (while the tab
    still displays e.g. `"Facebook - Google Chrome"`) from permanently disabling blocking.
    """
    if "focustime_blocked=1" not in (raw_url or "").lower():
        return False

    clean_title = _ZERO_WIDTH_RE.sub("", raw_title or "").strip()
    if not clean_title:
        return True

    low = clean_title.lower()
    if any(marker in low for marker in _SHIELD_NAV_TITLE_MARKERS):
        return True

    dash_clean = (dashboard_host or "deep-work-time.streamlit.app").strip().lower()
    if "://" in dash_clean:
        dash_clean = (urlparse(dash_clean).hostname or "deep-work-time.streamlit.app").lower()
    dash_clean = dash_clean.removeprefix("www.").strip("/")

    _clean_t, title_dom = infer_windows_browser_context_from_title(
        clean_title,
        dashboard_host=dash_clean or "deep-work-time.streamlit.app",
    )
    title_dom_low = (title_dom or "").lower().removeprefix("www.")
    if title_dom_low and (
        (dash_clean and (title_dom_low == dash_clean or title_dom_low.endswith(f".{dash_clean}")))
        or title_dom_low in {"localhost:8501", "localhost", "127.0.0.1", "google.com", "bing.com", "duckduckgo.com"}
    ):
        return True

    now = time.monotonic() if now_mono is None else float(now_mono)
    pending = _get_pending_redirect_attempt(adapter_id, hwnd, now_mono=now)
    if pending is not None and (now - pending[1]) < _REDIRECT_NAV_GRACE_SEC:
        return True

    return False


def _cache_get_uia_url(adapter_id: int, hwnd: int, window_title: str) -> str | None:
    if hwnd <= 0 or not window_title:
        return None
    key = (adapter_id, hwnd, window_title)
    entry = _UIA_ADDRESS_CACHE.get(key)
    if entry is None or time.monotonic() - entry[1] >= _UIA_CACHE_TTL_SEC:
        return None
    return entry[0]


def _cache_put_uia_url(adapter_id: int, hwnd: int, window_title: str, raw_url: str) -> None:
    if hwnd <= 0 or not window_title:
        return
    key = (adapter_id, hwnd, window_title)
    _UIA_ADDRESS_CACHE[key] = (raw_url, time.monotonic())
    _UIA_ADDRESS_CACHE.move_to_end(key)
    while len(_UIA_ADDRESS_CACHE) > _UIA_CACHE_MAX_SIZE:
        _UIA_ADDRESS_CACHE.popitem(last=False)


def _cache_evict_hwnd(adapter_id: int, hwnd: int) -> None:
    if hwnd <= 0:
        return
    stale_keys = [k for k in _UIA_ADDRESS_CACHE if k[0] == adapter_id and k[1] == hwnd]
    for k in stale_keys:
        _UIA_ADDRESS_CACHE.pop(k, None)


UIA_ButtonControlTypeId = 50000
UIA_ComboBoxControlTypeId = 50003
UIA_EditControlTypeId = 50004
UIA_HyperlinkControlTypeId = 50005
UIA_ImageControlTypeId = 50006
UIA_ListControlTypeId = 50008
UIA_MenuItemControlTypeId = 50011
UIA_ScrollBarControlTypeId = 50014
UIA_TabControlTypeId = 50018
UIA_TabItemControlTypeId = 50019
UIA_TextControlTypeId = 50020
UIA_ToolBarControlTypeId = 50021
UIA_TreeControlTypeId = 50023
UIA_DocumentControlTypeId = 50030
UIA_SeparatorControlTypeId = 50038

_SKIP_SUBTREE_CONTROL_TYPES: frozenset[int] = frozenset(
    {
        UIA_DocumentControlTypeId,  # Never descend into rendered web DOM
        UIA_ButtonControlTypeId,
        UIA_HyperlinkControlTypeId,
        UIA_ImageControlTypeId,
        UIA_MenuItemControlTypeId,
        UIA_ScrollBarControlTypeId,
        UIA_TabItemControlTypeId,
        UIA_TextControlTypeId,
        UIA_SeparatorControlTypeId,
    }
)
_DEFER_SUBTREE_CONTROL_TYPES: frozenset[int] = frozenset(
    {
        UIA_TabControlTypeId,
        UIA_ListControlTypeId,
        UIA_TreeControlTypeId,
    }
)
_ADDRESS_BAR_MARKERS: tuple[str, ...] = (
    "urlbar-input",
    "addresseditbox",
    "omnibox",
    "view_1012",
    "address and search",
    "address bar",
    "search or enter",
    "search or type",
    "địa chỉ",
)


def _is_address_bar_meta(meta_low: str) -> bool:
    return any(m in meta_low for m in _ADDRESS_BAR_MARKERS) or bool(_URL_WORD_RE.search(meta_low))
_HIGH_PRIORITY_CONTAINER_MARKERS: tuple[str, ...] = (
    "toolbar",
    "location",
    "nav-bar",
    "navigation",
    "omnibox",
    "urlbar",
    "address",
)


def _priority_walk_omnibox(
    root: Any,
    *,
    get_control_type: Any,
    get_meta: Any,
    read_value: Any,
    get_children: Any,
    release: Any,
    write_value: Any | None = None,
    set_new_url: str | None = None,
    skip_if_shielded: bool = True,
    max_visited: int = 600,
    max_depth: int = 14,
    max_siblings: int = 128,
    max_elapsed_sec: float = 0.08,
) -> tuple[str, bool]:
    """
    Priority-ordered UIA ControlView traversal locating a browser address bar without
    touching `UIA_DocumentControlTypeId` (web DOM) or using Win64-sensitive VARIANT calls.

    Prioritizes toolbars / location containers ahead of generic panes and defers tab/list/tree
    subtrees so deep Chromium windows (depth 8-12+) with many open tabs or bookmarks still
    resolve the real omnibox URL within a strict time budget.

    Returns `(found_value, write_ok)`. Every child element yielded by `get_children` is
    released exactly once via `release`.
    """
    urgent_q: deque[tuple[Any, int, bool]] = deque([(root, 0, False)])
    normal_q: deque[tuple[Any, int, bool]] = deque()
    low_q: deque[tuple[Any, int, bool]] = deque()
    visited = 0
    fallback_url_val = ""
    first_addr_val = ""
    deadline = time.monotonic() + max(0.01, float(max_elapsed_sec))

    try:
        while (urgent_q or normal_q or low_q) and visited < max_visited:
            if visited > 0 and time.monotonic() >= deadline:
                break
            if urgent_q:
                cur_elem, depth, should_release = urgent_q.popleft()
            elif normal_q:
                cur_elem, depth, should_release = normal_q.popleft()
            else:
                cur_elem, depth, should_release = low_q.popleft()
            visited += 1
            try:
                ctrl_type = get_control_type(cur_elem)
                if ctrl_type is None or ctrl_type in _SKIP_SUBTREE_CONTROL_TYPES:
                    continue

                meta = ""
                is_input = ctrl_type in (UIA_EditControlTypeId, UIA_ComboBoxControlTypeId)
                if is_input or (
                    depth < max_depth and ctrl_type not in _DEFER_SUBTREE_CONTROL_TYPES
                ):
                    meta = (get_meta(cur_elem) or "").lower()

                if is_input:
                    is_addr_box = _is_address_bar_meta(meta)
                    cur_val = str(read_value(cur_elem) or "").strip()

                    if (
                        set_new_url is not None
                        and write_value is not None
                        and is_addr_box
                        and ctrl_type == UIA_EditControlTypeId
                    ):
                        if skip_if_shielded and "focustime_blocked=1" in cur_val.lower():
                            return cur_val, True
                        if write_value(cur_elem, set_new_url):
                            return set_new_url, True

                    if is_addr_box and cur_val:
                        if normalize_omnibox_url(cur_val)[0]:
                            return cur_val, False
                        if not first_addr_val:
                            first_addr_val = cur_val
                    elif not fallback_url_val and cur_val and normalize_omnibox_url(cur_val)[0]:
                        fallback_url_val = cur_val

                    # Pure Edit inputs are leaves; ComboBox wrappers may still hold an inner Edit.
                    if ctrl_type == UIA_EditControlTypeId:
                        continue

                if depth < max_depth:
                    if ctrl_type in _DEFER_SUBTREE_CONTROL_TYPES:
                        target_q = low_q
                    elif ctrl_type == UIA_ToolBarControlTypeId or (
                        meta and any(m in meta for m in _HIGH_PRIORITY_CONTAINER_MARKERS)
                    ):
                        target_q = urgent_q
                    else:
                        target_q = normal_q
                    for child in get_children(cur_elem, max_siblings):
                        target_q.append((child, depth + 1, True))
            finally:
                if should_release:
                    release(cur_elem)

        return (fallback_url_val or first_addr_val), False
    finally:
        for q in (urgent_q, normal_q, low_q):
            while q:
                rem_elem, _, rem_rel = q.popleft()
                if rem_rel:
                    release(rem_elem)


if sys.platform == "win32":

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DESKTOP_READOBJECTS = 0x0001
    DESKTOP_SWITCHDESKTOP = 0x0100
    UOI_NAME = 2
    SW_MINIMIZE = 6
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_CHAR = 0x0102
    VK_RETURN = 0x0D
    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_L = 0x4C
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    MAPVK_VK_TO_VSC = 0

    COINIT_MULTITHREADED = 0x0
    RPC_E_CHANGED_MODE = -2147417850  # 0x80010106
    CLSCTX_INPROC_SERVER = 0x1
    CLSCTX_ALL = 0x17

    UIA_ValuePatternId = 10002

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_parts(
            cls,
            d1: int,
            d2: int,
            d3: int,
            d4: tuple[int, int, int, int, int, int, int, int],
        ) -> _GUID:
            return cls(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("dwTime", wintypes.DWORD),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("u", _INPUT_UNION),
        ]

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    CLSID_MMDeviceEnumerator = _GUID.from_parts(
        0xBCDE0395, 0xE52F, 0x467C, (0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E)
    )
    IID_IMMDeviceEnumerator = _GUID.from_parts(
        0xA95664D2, 0x9614, 0x4F35, (0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6)
    )
    IID_IAudioMeterInformation = _GUID.from_parts(
        0xC02216F6, 0x8C67, 0x4B5B, (0x9D, 0x00, 0xD0, 0x08, 0xE7, 0x3E, 0x00, 0x64)
    )

    CLSID_CUIAutomation = _GUID.from_parts(
        0xFF48DBA4, 0x60EF, 0x4201, (0xAA, 0x87, 0x54, 0x10, 0x3E, 0xEF, 0x59, 0x4E)
    )
    IID_IUIAutomation = _GUID.from_parts(
        0x30CBE57D, 0xD9D0, 0x452A, (0xAB, 0x13, 0x7A, 0xC5, 0xAC, 0x48, 0x25, 0xEE)
    )
    IID_IUIAutomationValuePattern = _GUID.from_parts(
        0xA94CD8B1, 0x0844, 0x4CD6, (0x9D, 0x2D, 0x64, 0x05, 0x37, 0xAB, 0x39, 0xE9)
    )

    def _com_vtable_fn(obj_ptr: ctypes.c_void_p, index: int, restype: Any, *argtypes: Any) -> Any:
        vtbl_ptr = ctypes.cast(obj_ptr, ctypes.POINTER(ctypes.c_void_p)).contents.value
        fn_addr = ctypes.cast(vtbl_ptr, ctypes.POINTER(ctypes.c_void_p))[index]
        proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
        return proto(fn_addr)

    def _com_release(obj_ptr: ctypes.c_void_p) -> None:
        if obj_ptr and obj_ptr.value:
            try:
                rel = _com_vtable_fn(obj_ptr, 2, wintypes.ULONG)
                rel(obj_ptr)
            except OSError:
                pass

    class _Win32Bindings:
        """Isolated Win32 DLL bindings with explicit 64-bit-safe `argtypes` & `restype`."""

        def __init__(self) -> None:
            self.user32 = ctypes.WinDLL("user32", use_last_error=True)
            self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self.version = ctypes.WinDLL("version", use_last_error=True)
            self.ole32 = ctypes.WinDLL("ole32")
            self.oleaut32 = ctypes.WinDLL("oleaut32")

            self.user32.GetForegroundWindow.argtypes = []
            self.user32.GetForegroundWindow.restype = wintypes.HWND

            self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            self.user32.GetWindowTextLengthW.restype = ctypes.c_int

            self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            self.user32.GetWindowTextW.restype = ctypes.c_int

            self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            self.user32.GetClassNameW.restype = ctypes.c_int

            self.user32.GetWindowThreadProcessId.argtypes = [
                wintypes.HWND,
                ctypes.POINTER(wintypes.DWORD),
            ]
            self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD

            self.user32.EnumChildWindows.argtypes = [
                wintypes.HWND,
                WNDENUMPROC,
                wintypes.LPARAM,
            ]
            self.user32.EnumChildWindows.restype = wintypes.BOOL

            self.user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
            self.user32.GetLastInputInfo.restype = wintypes.BOOL

            self.user32.OpenInputDesktop.argtypes = [
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
            ]
            self.user32.OpenInputDesktop.restype = wintypes.HANDLE

            self.user32.GetUserObjectInformationW.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
            ]
            self.user32.GetUserObjectInformationW.restype = wintypes.BOOL

            self.user32.CloseDesktop.argtypes = [wintypes.HANDLE]
            self.user32.CloseDesktop.restype = wintypes.BOOL

            self.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            self.user32.ShowWindow.restype = wintypes.BOOL

            self.user32.PostMessageW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                wintypes.WPARAM,
                wintypes.LPARAM,
            ]
            self.user32.PostMessageW.restype = wintypes.BOOL

            self.user32.SendInput.argtypes = [
                wintypes.UINT,
                ctypes.POINTER(_INPUT),
                ctypes.c_int,
            ]
            self.user32.SendInput.restype = wintypes.UINT

            self.user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
            self.user32.MapVirtualKeyW.restype = wintypes.UINT

            self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            self.user32.GetAsyncKeyState.restype = ctypes.c_short

            self.kernel32.GetTickCount64.argtypes = []
            self.kernel32.GetTickCount64.restype = ctypes.c_ulonglong

            self.kernel32.OpenProcess.argtypes = [
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
            ]
            self.kernel32.OpenProcess.restype = wintypes.HANDLE

            self.kernel32.QueryFullProcessImageNameW.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.LPWSTR,
                ctypes.POINTER(wintypes.DWORD),
            ]
            self.kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

            self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            self.kernel32.CloseHandle.restype = wintypes.BOOL

            self.version.GetFileVersionInfoSizeW.argtypes = [
                wintypes.LPCWSTR,
                ctypes.POINTER(wintypes.DWORD),
            ]
            self.version.GetFileVersionInfoSizeW.restype = wintypes.DWORD

            self.version.GetFileVersionInfoW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
            ]
            self.version.GetFileVersionInfoW.restype = wintypes.BOOL

            self.version.VerQueryValueW.argtypes = [
                ctypes.c_void_p,
                wintypes.LPCWSTR,
                ctypes.POINTER(ctypes.c_void_p),
                ctypes.POINTER(wintypes.UINT),
            ]
            self.version.VerQueryValueW.restype = wintypes.BOOL

            self.ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
            self.ole32.CoInitializeEx.restype = ctypes.c_long

            self.ole32.CoUninitialize.argtypes = []
            self.ole32.CoUninitialize.restype = None

            self.ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(_GUID),
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(_GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            self.ole32.CoCreateInstance.restype = ctypes.c_long

            self.oleaut32.SysAllocString.argtypes = [wintypes.LPCWSTR]
            self.oleaut32.SysAllocString.restype = ctypes.c_void_p

            self.oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
            self.oleaut32.SysFreeString.restype = None

    _DLLS: _Win32Bindings | None = None

    def _dlls() -> _Win32Bindings:
        global _DLLS
        if _DLLS is None:
            _DLLS = _Win32Bindings()
        return _DLLS

    def _user_has_blocking_modifier_pressed() -> bool:
        u32 = _dlls().user32
        for vk in (VK_CONTROL, VK_SHIFT, VK_MENU, VK_LWIN, VK_RWIN):
            if u32.GetAsyncKeyState(vk) & 0x8000:
                return True
        return False

    def _make_vk_input(vk: int, scan: int, *, is_keyup: bool = False) -> _INPUT:
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.u.ki.wVk = vk
        inp.u.ki.wScan = scan
        inp.u.ki.dwFlags = KEYEVENTF_KEYUP if is_keyup else 0
        inp.u.ki.time = 0
        inp.u.ki.dwExtraInfo = 0
        return inp

    def _make_unicode_input(code_unit: int, *, is_keyup: bool = False) -> _INPUT:
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.u.ki.wVk = 0
        inp.u.ki.wScan = code_unit
        inp.u.ki.dwFlags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if is_keyup else 0)
        inp.u.ki.time = 0
        inp.u.ki.dwExtraInfo = 0
        return inp

    def _send_vk_return_via_sendinput(hwnd: int) -> bool:
        u32 = _dlls().user32
        if int(u32.GetForegroundWindow() or 0) != hwnd or _user_has_blocking_modifier_pressed():
            return False
        scan = int(u32.MapVirtualKeyW(VK_RETURN, MAPVK_VK_TO_VSC) or 0x1C)
        events = (_INPUT * 2)(
            _make_vk_input(VK_RETURN, scan, is_keyup=False),
            _make_vk_input(VK_RETURN, scan, is_keyup=True),
        )
        return int(u32.SendInput(2, events, ctypes.sizeof(_INPUT))) == 2

    def _post_vk_return_fallback(hwnd: int) -> bool:
        u32 = _dlls().user32
        scan = int(u32.MapVirtualKeyW(VK_RETURN, MAPVK_VK_TO_VSC) or 0x1C)
        lp_down = _build_key_lparam(scan, is_keyup=False)
        lp_up = _build_key_lparam(scan, is_keyup=True)
        ok_down = bool(u32.PostMessageW(hwnd, WM_KEYDOWN, VK_RETURN, lp_down))
        u32.PostMessageW(hwnd, WM_CHAR, VK_RETURN, lp_down)
        ok_up = bool(u32.PostMessageW(hwnd, WM_KEYUP, VK_RETURN, lp_up))
        return ok_down and ok_up

    def _send_ctrl_l_via_sendinput(hwnd: int) -> bool:
        u32 = _dlls().user32
        if int(u32.GetForegroundWindow() or 0) != hwnd or _user_has_blocking_modifier_pressed():
            return False
        scan_ctrl = int(u32.MapVirtualKeyW(VK_CONTROL, MAPVK_VK_TO_VSC) or 0x1D)
        scan_l = int(u32.MapVirtualKeyW(VK_L, MAPVK_VK_TO_VSC) or 0x26)
        events = (_INPUT * 4)(
            _make_vk_input(VK_CONTROL, scan_ctrl, is_keyup=False),
            _make_vk_input(VK_L, scan_l, is_keyup=False),
            _make_vk_input(VK_L, scan_l, is_keyup=True),
            _make_vk_input(VK_CONTROL, scan_ctrl, is_keyup=True),
        )
        sent = int(u32.SendInput(4, events, ctypes.sizeof(_INPUT)))
        if 0 < sent < 4:
            rel_ctrl = (_INPUT * 1)(_make_vk_input(VK_CONTROL, scan_ctrl, is_keyup=True))
            u32.SendInput(1, rel_ctrl, ctypes.sizeof(_INPUT))
            return False
        return sent == 4

    def _send_ctrl_l_and_url_via_sendinput(hwnd: int, target_url: str) -> bool:
        u32 = _dlls().user32
        if not target_url or not _send_ctrl_l_via_sendinput(hwnd):
            return False
        time.sleep(0.05)
        if int(u32.GetForegroundWindow() or 0) != hwnd or _user_has_blocking_modifier_pressed():
            return False

        raw_u16 = target_url.encode("utf-16-le")
        code_units = [
            int.from_bytes(raw_u16[idx : idx + 2], "little") for idx in range(0, len(raw_u16), 2)
        ]
        chunk_size = 16
        for start in range(0, len(code_units), chunk_size):
            if int(u32.GetForegroundWindow() or 0) != hwnd or _user_has_blocking_modifier_pressed():
                return False
            chunk = code_units[start : start + chunk_size]
            ev_count = len(chunk) * 2
            events = (_INPUT * ev_count)()
            pos = 0
            for cu in chunk:
                events[pos] = _make_unicode_input(cu, is_keyup=False)
                events[pos + 1] = _make_unicode_input(cu, is_keyup=True)
                pos += 2
            if int(u32.SendInput(ev_count, events, ctypes.sizeof(_INPUT))) != ev_count:
                return False

        time.sleep(0.03)
        return _send_vk_return_via_sendinput(hwnd)

    @lru_cache(maxsize=512)
    def _cached_win32_version_metadata(exe_path: str) -> tuple[str, str]:
        if not exe_path:
            return "", ""
        dll = _dlls()
        dummy = wintypes.DWORD(0)
        size = dll.version.GetFileVersionInfoSizeW(exe_path, ctypes.byref(dummy))
        if not size:
            return "", ""
        buf = ctypes.create_string_buffer(size)
        if not dll.version.GetFileVersionInfoW(exe_path, 0, size, buf):
            return "", ""

        lang_codes: list[str] = []
        val_ptr = ctypes.c_void_p()
        val_len = wintypes.UINT(0)
        if (
            dll.version.VerQueryValueW(
                buf,
                r"\VarFileInfo\Translation",
                ctypes.byref(val_ptr),
                ctypes.byref(val_len),
            )
            and val_ptr.value
            and val_len.value >= 4
        ):
            words = ctypes.cast(val_ptr, ctypes.POINTER(wintypes.WORD))
            pair_count = val_len.value // 4
            for idx in range(pair_count):
                lang_id = words[idx * 2]
                code_page = words[idx * 2 + 1]
                lang_codes.append(f"{lang_id:04x}{code_page:04x}")

        for fallback_code in ("040904b0", "040904e4", "04090000", "000004b0"):
            if fallback_code not in lang_codes:
                lang_codes.append(fallback_code)

        def _query_str(field_name: str) -> str:
            for code in lang_codes:
                p_str = ctypes.c_void_p()
                s_len = wintypes.UINT(0)
                sub_block = f"\\StringFileInfo\\{code}\\{field_name}"
                if (
                    dll.version.VerQueryValueW(
                        buf, sub_block, ctypes.byref(p_str), ctypes.byref(s_len)
                    )
                    and p_str.value
                    and s_len.value > 0
                ):
                    text = ctypes.wstring_at(p_str.value).strip()
                    if text:
                        return text
            return ""

        return _query_str("FileDescription"), _query_str("CompanyName")

    @lru_cache(maxsize=256)
    def _cached_registry_publisher(exe_name: str) -> str:
        if not exe_name or winreg is None:
            return ""
        uninstall_paths = (
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            ),
        )
        stem = exe_name.removesuffix(".exe").lower()
        for root, subkey in uninstall_paths:
            try:
                with winreg.OpenKey(root, subkey) as h_uninstall:
                    count, _, _ = winreg.QueryInfoKey(h_uninstall)
                    for idx in range(min(count, 400)):
                        try:
                            child_name = winreg.EnumKey(h_uninstall, idx)
                            with winreg.OpenKey(h_uninstall, child_name) as h_app:
                                disp_icon = ""
                                disp_name = ""
                                pub = ""
                                try:
                                    pub = str(winreg.QueryValueEx(h_app, "Publisher")[0] or "")
                                except OSError:
                                    continue
                                if not pub:
                                    continue
                                try:
                                    disp_icon = str(
                                        winreg.QueryValueEx(h_app, "DisplayIcon")[0] or ""
                                    ).lower()
                                except OSError:
                                    pass
                                try:
                                    disp_name = str(
                                        winreg.QueryValueEx(h_app, "DisplayName")[0] or ""
                                    ).lower()
                                except OSError:
                                    pass
                                if exe_name in disp_icon or (len(stem) >= 4 and stem in disp_name):
                                    return pub.strip()
                        except OSError:
                            continue
            except OSError:
                continue
        return ""

    class _NativeWin32Adapter:
        """Real Windows 10/11 telemetry & control backend via Win32 + COM vtables."""

        def get_foreground_window(self) -> int:
            hwnd = _dlls().user32.GetForegroundWindow()
            return int(hwnd or 0)

        def get_window_text(self, hwnd: int) -> str:
            if hwnd <= 0:
                return ""
            u32 = _dlls().user32
            length = u32.GetWindowTextLengthW(hwnd)
            buf_len = max(length + 2, 256)
            buf = ctypes.create_unicode_buffer(buf_len)
            copied = u32.GetWindowTextW(hwnd, buf, buf_len)
            return buf.value.strip() if copied > 0 else ""

        def get_window_pid(self, hwnd: int) -> int:
            if hwnd <= 0:
                return 0
            pid = wintypes.DWORD(0)
            _dlls().user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return int(pid.value)

        def enum_child_window_pids(self, hwnd: int) -> list[int]:
            if hwnd <= 0:
                return []
            u32 = _dlls().user32
            core_pids: list[int] = []
            other_pids: list[int] = []

            @WNDENUMPROC
            def _callback(child_hwnd: int, _lparam: int) -> bool:
                cpid = wintypes.DWORD(0)
                u32.GetWindowThreadProcessId(child_hwnd, ctypes.byref(cpid))
                pid_val = int(cpid.value)
                if pid_val > 0:
                    cls_buf = ctypes.create_unicode_buffer(128)
                    u32.GetClassNameW(child_hwnd, cls_buf, 128)
                    if "CoreWindow" in cls_buf.value:
                        if pid_val not in core_pids:
                            core_pids.append(pid_val)
                    elif pid_val not in other_pids:
                        other_pids.append(pid_val)
                return True

            u32.EnumChildWindows(hwnd, _callback, 0)
            return core_pids + [p for p in other_pids if p not in core_pids]

        def get_process_image_path(self, pid: int) -> str:
            if pid <= 0:
                return ""
            k32 = _dlls().kernel32
            hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            if not hproc:
                return ""
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    return buf.value.strip()
                return ""
            finally:
                k32.CloseHandle(hproc)

        def get_file_version_metadata(self, exe_path: str) -> tuple[str, str]:
            return _cached_win32_version_metadata(exe_path)

        def query_registry_publisher(self, exe_name: str, exe_path: str = "") -> str:
            return _cached_registry_publisher(_basename_lower(exe_name) or _basename_lower(exe_path))

        def get_last_input_tick_ms(self) -> int | None:
            info = _LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if not _dlls().user32.GetLastInputInfo(ctypes.byref(info)):
                return None
            return int(info.dwTime)

        def get_tick_count64_ms(self) -> int:
            return int(_dlls().kernel32.GetTickCount64())

        def is_workstation_locked(self) -> bool:
            u32 = _dlls().user32
            hdesk = u32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
            if not hdesk:
                err = ctypes.get_last_error()
                fg = u32.GetForegroundWindow()
                # When locked via Win+L, OpenInputDesktop fails with ERROR_ACCESS_DENIED (5).
                # In headless CI with no interactive desktop (fg == 0), only treat err == 5 if fg != 0.
                return bool(err == 5 and fg)
            try:
                buf = ctypes.create_unicode_buffer(128)
                needed = wintypes.DWORD(0)
                if u32.GetUserObjectInformationW(
                    hdesk,
                    UOI_NAME,
                    buf,
                    ctypes.sizeof(buf),
                    ctypes.byref(needed),
                ):
                    desk_name = buf.value.strip().lower()
                    if desk_name and desk_name != "default":
                        return True
                return False
            finally:
                u32.CloseDesktop(hdesk)

        def get_audio_peak_value(self) -> float:
            dll = _dlls()
            hr_init = dll.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
            must_uninit = hr_init in (0, 1)
            p_enum = ctypes.c_void_p()
            p_dev = ctypes.c_void_p()
            p_meter = ctypes.c_void_p()
            try:
                hr = dll.ole32.CoCreateInstance(
                    ctypes.byref(CLSID_MMDeviceEnumerator),
                    None,
                    CLSCTX_ALL,
                    ctypes.byref(IID_IMMDeviceEnumerator),
                    ctypes.byref(p_enum),
                )
                if hr < 0 or not p_enum.value:
                    return 0.0

                # IMMDeviceEnumerator::GetDefaultAudioEndpoint (vtable index 4)
                get_endpoint = _com_vtable_fn(
                    p_enum,
                    4,
                    ctypes.c_long,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                # eRender = 0, eMultimedia = 1 (fallback eConsole = 0)
                hr = get_endpoint(p_enum, 0, 1, ctypes.byref(p_dev))
                if hr < 0 or not p_dev.value:
                    hr = get_endpoint(p_enum, 0, 0, ctypes.byref(p_dev))
                if hr < 0 or not p_dev.value:
                    return 0.0

                # IMMDevice::Activate (vtable index 3)
                activate = _com_vtable_fn(
                    p_dev,
                    3,
                    ctypes.c_long,
                    ctypes.POINTER(_GUID),
                    wintypes.DWORD,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                hr = activate(
                    p_dev,
                    ctypes.byref(IID_IAudioMeterInformation),
                    CLSCTX_ALL,
                    None,
                    ctypes.byref(p_meter),
                )
                if hr < 0 or not p_meter.value:
                    return 0.0

                # IAudioMeterInformation::GetPeakValue (vtable index 3)
                get_peak = _com_vtable_fn(
                    p_meter,
                    3,
                    ctypes.c_long,
                    ctypes.POINTER(ctypes.c_float),
                )
                peak = ctypes.c_float(0.0)
                hr = get_peak(p_meter, ctypes.byref(peak))
                if hr < 0:
                    return 0.0
                return max(0.0, float(peak.value))
            except OSError:
                return 0.0
            finally:
                _com_release(p_meter)
                _com_release(p_dev)
                _com_release(p_enum)
                if must_uninit:
                    dll.ole32.CoUninitialize()

        def is_uia_available(self) -> bool:
            dll = _dlls()
            hr_init = dll.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
            must_uninit = hr_init in (0, 1)
            p_uia = ctypes.c_void_p()
            try:
                hr = dll.ole32.CoCreateInstance(
                    ctypes.byref(CLSID_CUIAutomation),
                    None,
                    CLSCTX_INPROC_SERVER,
                    ctypes.byref(IID_IUIAutomation),
                    ctypes.byref(p_uia),
                )
                return bool(hr >= 0 and p_uia.value)
            except OSError:
                return False
            finally:
                _com_release(p_uia)
                if must_uninit:
                    dll.ole32.CoUninitialize()

        def _bstr_to_str(self, bstr_ptr: ctypes.c_void_p) -> str:
            if not bstr_ptr or not bstr_ptr.value:
                return ""
            try:
                return ctypes.wstring_at(bstr_ptr.value)
            finally:
                _dlls().oleaut32.SysFreeString(bstr_ptr)

        def _walk_browser_toolbar_omnibox(
            self,
            hwnd: int,
            set_new_url: str | None = None,
            *,
            skip_if_shielded: bool = True,
            max_elapsed_sec: float | None = None,
        ) -> tuple[str, bool, bool]:
            """
            Walk browser chrome via `IUIAutomationTreeWalker` (`ControlViewWalker`) using
            priority traversal, skipping `UIA_DocumentControlTypeId` (web DOM) and pure leaf
            controls so deep Chrome/Edge/Brave/Firefox windows resolve the real omnibox URL.
            Returns `(found_value, uia_ok, write_ok)`.
            """
            if hwnd <= 0:
                return "", False, False
            dll = _dlls()
            hr_init = dll.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
            must_uninit = hr_init in (0, 1)
            p_uia = ctypes.c_void_p()
            p_root = ctypes.c_void_p()
            p_walker = ctypes.c_void_p()
            try:
                hr = dll.ole32.CoCreateInstance(
                    ctypes.byref(CLSID_CUIAutomation),
                    None,
                    CLSCTX_INPROC_SERVER,
                    ctypes.byref(IID_IUIAutomation),
                    ctypes.byref(p_uia),
                )
                if hr < 0 or not p_uia.value:
                    return "", False, False

                elem_from_hwnd = _com_vtable_fn(
                    p_uia,
                    6,
                    ctypes.c_long,
                    wintypes.HWND,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                if elem_from_hwnd(p_uia, hwnd, ctypes.byref(p_root)) < 0 or not p_root.value:
                    return "", True, False

                # IUIAutomation::get_ControlViewWalker is at vtable index 14 (13 is CreateTreeWalker with 2 args!)
                get_walker = _com_vtable_fn(
                    p_uia,
                    14,
                    ctypes.c_long,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                if get_walker(p_uia, ctypes.byref(p_walker)) < 0 or not p_walker.value:
                    return "", True, False

                first_child_fn = _com_vtable_fn(
                    p_walker,
                    4,
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )
                next_sibling_fn = _com_vtable_fn(
                    p_walker,
                    6,
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_void_p),
                )

                def _get_ctrl_type(cur_elem: ctypes.c_void_p) -> int | None:
                    ctrl_type = ctypes.c_int(0)
                    get_ctrl = _com_vtable_fn(
                        cur_elem, 21, ctypes.c_long, ctypes.POINTER(ctypes.c_int)
                    )
                    if get_ctrl(cur_elem, ctypes.byref(ctrl_type)) < 0:
                        return None
                    return int(ctrl_type.value)

                def _get_meta(cur_elem: ctypes.c_void_p) -> str:
                    b_aid = ctypes.c_void_p()
                    b_name = ctypes.c_void_p()
                    b_cls = ctypes.c_void_p()
                    _com_vtable_fn(
                        cur_elem, 29, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
                    )(cur_elem, ctypes.byref(b_aid))
                    _com_vtable_fn(
                        cur_elem, 23, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
                    )(cur_elem, ctypes.byref(b_name))
                    _com_vtable_fn(
                        cur_elem, 30, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p)
                    )(cur_elem, ctypes.byref(b_cls))
                    return " ".join(
                        (
                            self._bstr_to_str(b_aid),
                            self._bstr_to_str(b_name),
                            self._bstr_to_str(b_cls),
                        )
                    )

                def _get_val_pattern(cur_elem: ctypes.c_void_p) -> ctypes.c_void_p:
                    p_val_pat = ctypes.c_void_p()
                    get_pat_as = _com_vtable_fn(
                        cur_elem,
                        14,
                        ctypes.c_long,
                        ctypes.c_int,
                        ctypes.POINTER(_GUID),
                        ctypes.POINTER(ctypes.c_void_p),
                    )
                    if (
                        get_pat_as(
                            cur_elem,
                            UIA_ValuePatternId,
                            ctypes.byref(IID_IUIAutomationValuePattern),
                            ctypes.byref(p_val_pat),
                        )
                        >= 0
                        and p_val_pat.value
                    ):
                        return p_val_pat
                    return ctypes.c_void_p()

                def _read_value(cur_elem: ctypes.c_void_p) -> str:
                    p_val_pat = _get_val_pattern(cur_elem)
                    if not p_val_pat.value:
                        return ""
                    try:
                        b_val = ctypes.c_void_p()
                        get_val = _com_vtable_fn(
                            p_val_pat,
                            4,
                            ctypes.c_long,
                            ctypes.POINTER(ctypes.c_void_p),
                        )
                        if get_val(p_val_pat, ctypes.byref(b_val)) >= 0:
                            return self._bstr_to_str(b_val).strip()
                        return ""
                    finally:
                        _com_release(p_val_pat)

                def _write_value(cur_elem: ctypes.c_void_p, target_url: str) -> bool:
                    p_val_pat = _get_val_pattern(cur_elem)
                    if not p_val_pat.value:
                        return False
                    try:
                        # Skip read-only ValuePatterns so Ctrl+L + SendInput fallback takes over
                        is_ro = wintypes.BOOL(0)
                        get_ro = _com_vtable_fn(
                            p_val_pat, 5, ctypes.c_long, ctypes.POINTER(wintypes.BOOL)
                        )
                        if get_ro(p_val_pat, ctypes.byref(is_ro)) >= 0 and bool(is_ro.value):
                            return False

                        is_fg = int(dll.user32.GetForegroundWindow() or 0) == hwnd
                        if is_fg and _user_has_blocking_modifier_pressed():
                            return False

                        # Enter real omnibox edit mode (Ctrl+L when foreground, else UIA SetFocus)
                        # so Chromium/Edge/Brave/Firefox reliably commit navigation on Enter.
                        used_ctrl_l = is_fg and _send_ctrl_l_via_sendinput(hwnd)
                        if used_ctrl_l:
                            time.sleep(0.04)
                        else:
                            _com_vtable_fn(cur_elem, 3, ctypes.c_long)(cur_elem)
                            time.sleep(0.03)

                        b_target = dll.oleaut32.SysAllocString(target_url)
                        if not b_target:
                            return False
                        try:
                            set_val = _com_vtable_fn(
                                p_val_pat, 3, ctypes.c_long, ctypes.c_void_p
                            )
                            if set_val(p_val_pat, b_target) < 0:
                                return False
                            time.sleep(0.03)
                            after_val = _read_value(cur_elem)
                            if "focustime_blocked=1" not in after_val.lower():
                                return False
                        finally:
                            dll.oleaut32.SysFreeString(b_target)

                        if int(dll.user32.GetForegroundWindow() or 0) == hwnd:
                            if _user_has_blocking_modifier_pressed():
                                return False
                            if _send_vk_return_via_sendinput(hwnd):
                                return True
                        return _post_vk_return_fallback(hwnd)
                    finally:
                        _com_release(p_val_pat)

                def _get_children(
                    cur_elem: ctypes.c_void_p,
                    max_siblings: int,
                ) -> list[ctypes.c_void_p]:
                    children: list[ctypes.c_void_p] = []
                    p_child = ctypes.c_void_p()
                    try:
                        if (
                            first_child_fn(p_walker, cur_elem, ctypes.byref(p_child)) >= 0
                            and p_child.value
                        ):
                            cur_child = p_child
                            while cur_child and cur_child.value and len(children) < max_siblings:
                                children.append(cur_child)
                                p_next = ctypes.c_void_p()
                                if (
                                    next_sibling_fn(p_walker, cur_child, ctypes.byref(p_next))
                                    >= 0
                                    and p_next.value
                                ):
                                    cur_child = p_next
                                else:
                                    break
                        return children
                    except Exception:
                        for child in children:
                            _com_release(child)
                        raise

                budget = (
                    float(max_elapsed_sec)
                    if max_elapsed_sec is not None
                    else (0.25 if set_new_url is not None else 0.08)
                )
                found_val, write_ok = _priority_walk_omnibox(
                    p_root,
                    get_control_type=_get_ctrl_type,
                    get_meta=_get_meta,
                    read_value=_read_value,
                    write_value=_write_value if set_new_url is not None else None,
                    get_children=_get_children,
                    release=_com_release,
                    set_new_url=set_new_url,
                    skip_if_shielded=skip_if_shielded,
                    max_elapsed_sec=budget,
                )
                return found_val, True, write_ok
            except (OSError, ValueError, ctypes.ArgumentError):
                return "", False, False
            finally:
                _com_release(p_walker)
                _com_release(p_root)
                _com_release(p_uia)
                if must_uninit:
                    dll.ole32.CoUninitialize()

        def read_browser_address_bar(
            self,
            hwnd: int,
            exe_name: str = "",
            window_title: str = "",
        ) -> tuple[str, bool]:
            if hwnd <= 0:
                return "", self.is_uia_available()
            cached = _cache_get_uia_url(id(self), hwnd, window_title)
            if cached is not None:
                return cached, True
            raw_val, uia_ok, _ = self._walk_browser_toolbar_omnibox(hwnd, set_new_url=None)
            if uia_ok and window_title and raw_val and (
                "focustime_blocked=1" not in raw_val.lower()
                or _is_shield_nav_pending_or_loaded(id(self), hwnd, raw_val, window_title)
            ):
                _cache_put_uia_url(id(self), hwnd, window_title, raw_val)
            return raw_val, uia_ok

        def redirect_browser_tab(
            self,
            hwnd: int,
            exe_name: str,
            shield_url: str,
            force_resubmit: bool = False,
            attempt: int = 1,
        ) -> bool:
            target_hwnd = hwnd or self.get_foreground_window()
            if target_hwnd <= 0:
                return False

            fg_hwnd = self.get_foreground_window()
            is_fg = fg_hwnd == target_hwnd
            pid = self.get_window_pid(target_hwnd)
            exe_path = self.get_process_image_path(pid)
            exe_low = _basename_lower(exe_name)
            exe_matches = bool(
                exe_path
                and _basename_lower(exe_path) == exe_low
                and exe_low in ALL_WINDOWS_BROWSER_EXES
            )

            # Strategy 1: UIA omnibox walk (Ctrl+L/SetFocus + SetValue + read-back verify + SendInput Enter)
            if not force_resubmit or attempt <= 1:
                _, _, wrote = self._walk_browser_toolbar_omnibox(
                    target_hwnd,
                    set_new_url=shield_url,
                    skip_if_shielded=not force_resubmit,
                    max_elapsed_sec=0.25,
                )
                if wrote:
                    # Evict pre-navigation cache ONLY; never poison cache with shield_url under old title
                    _cache_evict_hwnd(id(self), target_hwnd)
                    _mark_pending_redirect(id(self), target_hwnd, shield_url, attempt=attempt)
                    return True

            # Strategy 2: In-place Ctrl+L + KEYEVENTF_UNICODE + VK_RETURN via SendInput
            if is_fg and exe_matches and attempt <= 2 and not _user_has_blocking_modifier_pressed():
                now_mono = time.monotonic()
                s2_key = (target_hwnd, shield_url)
                last_s2 = _STRATEGY2_COOLDOWN_BY_TARGET.get(s2_key, 0.0)
                if force_resubmit or (now_mono - last_s2) >= 2.0:
                    _STRATEGY2_COOLDOWN_BY_TARGET[s2_key] = now_mono
                    if _send_ctrl_l_and_url_via_sendinput(target_hwnd, shield_url):
                        _cache_evict_hwnd(id(self), target_hwnd)
                        _mark_pending_redirect(id(self), target_hwnd, shield_url, attempt=attempt)
                        return True

            # Strategy 3: Launch shield URL directly in the same browser exe only when still foreground
            if is_fg and exe_matches:
                now_mono = time.monotonic()
                last_ts = _REDIRECT_COOLDOWN_BY_TARGET.get(shield_url, 0.0)
                if now_mono - last_ts < 3.0:
                    return True
                try:
                    subprocess.Popen(  # noqa: S603
                        [exe_path, shield_url],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    _REDIRECT_COOLDOWN_BY_TARGET[shield_url] = now_mono
                    _cache_evict_hwnd(id(self), target_hwnd)
                    _mark_pending_redirect(id(self), target_hwnd, shield_url, attempt=attempt)
                    return True
                except OSError:
                    return False
            return False

        def minimize_window(self, hwnd: int) -> bool:
            if hwnd <= 0:
                return False
            return bool(_dlls().user32.ShowWindow(hwnd, SW_MINIMIZE))

    _NATIVE_WIN32_SINGLETON: _NativeWin32Adapter | None = None

    def _get_native_win32_adapter() -> Any:
        global _NATIVE_WIN32_SINGLETON
        if _NATIVE_WIN32_SINGLETON is None:
            _NATIVE_WIN32_SINGLETON = _NativeWin32Adapter()
        return _NATIVE_WIN32_SINGLETON

else:

    def _get_native_win32_adapter() -> Any:
        return None


# =============================================================================
# 7. Public Collector & Distraction Action Entrypoints (Contract A)
# =============================================================================


def _resolve_friendly_app_name(exe_name: str, file_description: str, window_title: str) -> str:
    desc = (file_description or "").strip()
    if desc:
        return desc
    exe_low = _basename_lower(exe_name)
    if exe_low in WINDOWS_KNOWN_DISPLAY_NAMES:
        return WINDOWS_KNOWN_DISPLAY_NAMES[exe_low]
    if exe_low:
        stem = exe_low.removesuffix(".exe").replace("_", " ").replace("-", " ").strip()
        if stem:
            return stem.title()
    return (window_title or "").strip() or "Windows Desktop"


def collect_windows_observation(
    enrich_browser: bool = True,
    adapter: Any | None = None,
) -> WindowsWindowObservation:
    """
    Capture a real-time Windows 10/11 foreground observation (or run cross-OS unit tests
    when an `adapter` is injected; falls back honestly to real host process metadata on
    non-Windows hosts when `adapter is None`).
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    active_adapter = adapter if adapter is not None else _get_native_win32_adapter()

    if active_adapter is None:
        host_exe = os.path.basename(sys.executable) or "python3"
        return WindowsWindowObservation(
            hwnd=0,
            pid=os.getpid(),
            app_name=f"{sys.platform}-host",
            exe_name=host_exe.lower(),
            exe_path=sys.executable,
            app_category="",
            window_title=f"{sys.platform}-headless-host",
            domain="",
            url="",
            idle_seconds=0.0,
            is_audible=False,
            is_locked=False,
            uia_available=False,
            automation_status="unsupported_os",
            timestamp=now_iso,
        )

    hwnd = int(getattr(active_adapter, "get_foreground_window", lambda: 0)() or 0)
    raw_title = (
        str(getattr(active_adapter, "get_window_text", lambda _h: "")(hwnd) or "").strip()
        if hwnd > 0
        else ""
    )
    pid = (
        int(getattr(active_adapter, "get_window_pid", lambda _h: 0)(hwnd) or 0)
        if hwnd > 0
        else 0
    )
    exe_path = (
        str(getattr(active_adapter, "get_process_image_path", lambda _p: "")(pid) or "").strip()
        if pid > 0
        else ""
    )
    exe_name = _basename_lower(exe_path)

    # UWP ApplicationFrameHost.exe CoreWindow child unwrapping
    if exe_name == "applicationframehost.exe" and hwnd > 0:
        child_pids_fn = getattr(active_adapter, "enum_child_window_pids", None)
        if callable(child_pids_fn):
            for child_pid in child_pids_fn(hwnd) or ():
                cpid = int(child_pid or 0)
                if cpid > 0 and cpid != pid:
                    child_path = str(
                        getattr(active_adapter, "get_process_image_path", lambda _p: "")(cpid)
                        or ""
                    ).strip()
                    child_exe = _basename_lower(child_path)
                    if child_exe and child_exe != "applicationframehost.exe":
                        pid = cpid
                        exe_path = child_path
                        exe_name = child_exe
                        break

    file_desc, company_name = ("", "")
    ver_fn = getattr(active_adapter, "get_file_version_metadata", None)
    if callable(ver_fn) and exe_path:
        meta = ver_fn(exe_path)
        if isinstance(meta, tuple) and len(meta) >= 2:
            file_desc = str(meta[0] or "").strip()
            company_name = str(meta[1] or "").strip()

    if not company_name and exe_name:
        reg_pub_fn = getattr(active_adapter, "query_registry_publisher", None)
        if callable(reg_pub_fn):
            company_name = str(reg_pub_fn(exe_name, exe_path) or "").strip()

    app_name = _resolve_friendly_app_name(exe_name, file_desc, raw_title)
    app_category = classify_windows_exe_category(
        exe_name,
        exe_path=exe_path,
        publisher=company_name,
    )

    # Hardware idle seconds (64-bit GetTickCount64 + LASTINPUTINFO) + Lock state
    idle_seconds = 0.0
    last_tick_fn = getattr(active_adapter, "get_last_input_tick_ms", None)
    tick64_fn = getattr(active_adapter, "get_tick_count64_ms", None)
    if callable(last_tick_fn) and callable(tick64_fn):
        last_tick = last_tick_fn()
        now_tick64 = tick64_fn()
        if last_tick is not None and now_tick64 is not None:
            idle_seconds = compute_idle_seconds_from_ticks(int(last_tick), int(now_tick64))
    else:
        direct_idle_fn = getattr(active_adapter, "get_hardware_idle_seconds", None)
        if callable(direct_idle_fn):
            idle_seconds = round(max(0.0, float(direct_idle_fn() or 0.0)), 2)

    lock_fn = getattr(active_adapter, "is_workstation_locked", None)
    desk_locked = bool(lock_fn()) if callable(lock_fn) else False
    is_locked = desk_locked or (exe_name in LOCK_SCREEN_EXES)
    if is_locked:
        idle_seconds = max(idle_seconds, LOCKED_MIN_IDLE_SECONDS)

    # WASAPI System Audio Peak > 0.0005
    peak_fn = getattr(active_adapter, "get_audio_peak_value", None)
    peak_val = float(peak_fn() or 0.0) if callable(peak_fn) else 0.0
    is_audible = peak_val > WASAPI_AUDIBLE_PEAK_THRESHOLD

    # UI Automation availability & 24-Browser URL / Title extraction
    uia_probe_fn = getattr(active_adapter, "is_uia_available", None)
    uia_available = bool(uia_probe_fn()) if callable(uia_probe_fn) else True

    domain = ""
    url = ""
    clean_title = raw_title
    is_browser = exe_name in ALL_WINDOWS_BROWSER_EXES

    if is_browser:
        dash_env = (
            os.getenv("LIFE_ANALYTICS_DASHBOARD_URL", "")
            or os.getenv("STREAMLIT_DASHBOARD_URL", "deep-work-time.streamlit.app")
        )
        title_clean, title_domain = infer_windows_browser_context_from_title(
            raw_title,
            dashboard_host=dash_env,
        )
        if title_clean:
            clean_title = title_clean

        if enrich_browser and hwnd > 0:
            raw_omnibox = ""
            uia_ok = uia_available
            cached_raw = _cache_get_uia_url(id(active_adapter), hwnd, raw_title)
            if cached_raw is not None:
                raw_omnibox = cached_raw
                uia_ok = True
            else:
                read_bar_fn = getattr(active_adapter, "read_browser_address_bar", None)
                if callable(read_bar_fn):
                    bar_res = read_bar_fn(hwnd, exe_name, raw_title)
                    if isinstance(bar_res, tuple) and len(bar_res) >= 2:
                        raw_omnibox = str(bar_res[0] or "").strip()
                        uia_ok = bool(bar_res[1])
                    else:
                        raw_omnibox = str(bar_res or "").strip()
                    if uia_ok and raw_title and raw_omnibox and (
                        "focustime_blocked=1" not in raw_omnibox.lower()
                        or _is_shield_nav_pending_or_loaded(
                            id(active_adapter),
                            hwnd,
                            raw_omnibox,
                            raw_title,
                            dashboard_host=dash_env,
                        )
                    ):
                        _cache_put_uia_url(id(active_adapter), hwnd, raw_title, raw_omnibox)
            uia_available = uia_ok

            if raw_omnibox:
                norm_domain, norm_url = normalize_omnibox_url(raw_omnibox)
                if norm_domain:
                    if "focustime_blocked=1" in norm_url.lower():
                        if title_domain and not _is_shield_nav_pending_or_loaded(
                            id(active_adapter),
                            hwnd,
                            norm_url,
                            raw_title,
                            dashboard_host=dash_env,
                        ):
                            # Stale unsubmitted shield URL left in omnibox while tab is still e.g. Facebook
                            domain = title_domain
                            url = ""
                        else:
                            domain = norm_domain
                            url = norm_url
                    else:
                        _clear_pending_redirect(id(active_adapter), hwnd)
                        domain = norm_domain
                        url = norm_url

            if domain:
                automation_status = "granted"
            elif title_domain:
                domain = title_domain
                automation_status = "granted" if uia_ok else "title_fallback"
            else:
                automation_status = "granted_or_idle" if uia_ok else "unavailable"
        else:
            if title_domain:
                domain = title_domain
            automation_status = "granted_or_idle" if uia_available else "unavailable"
    else:
        automation_status = "granted" if uia_available else "unavailable"

    if not clean_title:
        clean_title = app_name

    return WindowsWindowObservation(
        hwnd=hwnd,
        pid=pid,
        app_name=app_name,
        exe_name=exe_name,
        exe_path=exe_path,
        app_category=app_category,
        window_title=clean_title,
        domain=domain,
        url=url,
        idle_seconds=idle_seconds,
        is_audible=is_audible,
        is_locked=is_locked,
        uia_available=uia_available,
        automation_status=automation_status,
        timestamp=now_iso,
    )


def redirect_windows_browser_tab(
    exe_name: str,
    blocked_domain: str,
    dashboard_url: str = "",
    hwnd: int = 0,
    adapter: Any | None = None,
) -> bool:
    """
    Redirect an active distracting Windows browser tab across any of the 24 supported
    browsers to the FocusTime Shield URL without requiring a browser extension.
    """
    exe_low = _basename_lower(exe_name)
    if exe_low not in ALL_WINDOWS_BROWSER_EXES:
        return False

    resolved_dash = (
        dashboard_url
        or os.getenv("LIFE_ANALYTICS_DASHBOARD_URL", "")
        or os.getenv("STREAMLIT_DASHBOARD_URL", "https://deep-work-time.streamlit.app")
    ).strip().rstrip("/")
    shield_url = f"{resolved_dash}/?focustime_blocked=1&domain={quote(blocked_domain or '')}"

    active_adapter = adapter if adapter is not None else _get_native_win32_adapter()
    if active_adapter is None:
        return False

    target_hwnd = int(hwnd or getattr(active_adapter, "get_foreground_window", lambda: 0)() or 0)
    adapter_id = id(active_adapter)
    force_resubmit = False
    attempt = 1

    # Guard against re-redirecting a loaded/navigating shield tab, while retrying stale unsubmitted URLs
    read_bar_fn = getattr(active_adapter, "read_browser_address_bar", None)
    if callable(read_bar_fn) and target_hwnd > 0:
        win_title = str(
            getattr(active_adapter, "get_window_text", lambda _h: "")(target_hwnd) or ""
        )
        bar_res = read_bar_fn(target_hwnd, exe_low, win_title)
        cur_raw = str(bar_res[0] if isinstance(bar_res, tuple) else bar_res or "")
        if "focustime_blocked=1" in cur_raw.lower():
            if _is_shield_nav_pending_or_loaded(
                adapter_id,
                target_hwnd,
                cur_raw,
                win_title,
                dashboard_host=resolved_dash,
            ):
                return True
            prev = _get_pending_redirect_attempt(adapter_id, target_hwnd)
            attempt = (prev[2] + 1) if prev is not None else 2
            force_resubmit = True

    redirect_fn = getattr(active_adapter, "redirect_browser_tab", None)
    if callable(redirect_fn):
        if force_resubmit or attempt > 1:
            try:
                ok = bool(
                    redirect_fn(
                        target_hwnd,
                        exe_low,
                        shield_url,
                        force_resubmit=force_resubmit,
                        attempt=attempt,
                    )
                )
            except TypeError:
                ok = bool(redirect_fn(target_hwnd, exe_low, shield_url))
        else:
            ok = bool(redirect_fn(target_hwnd, exe_low, shield_url))
        if ok:
            _cache_evict_hwnd(adapter_id, target_hwnd)
            _mark_pending_redirect(adapter_id, target_hwnd, shield_url, attempt=attempt)
        return ok
    return False


def minimize_windows_window(
    hwnd: int,
    adapter: Any | None = None,
) -> bool:
    """Minimize a distracting native Windows application window (`SW_MINIMIZE`, non-destructive)."""
    if int(hwnd or 0) <= 0:
        return False
    active_adapter = adapter if adapter is not None else _get_native_win32_adapter()
    if active_adapter is None:
        return False
    min_fn = getattr(active_adapter, "minimize_window", None)
    if callable(min_fn):
        return bool(min_fn(int(hwnd)))
    return False
