"""
Windows 10/11 2-Layer Hyper-Focus Distraction Rules & 5.0s Safe Grace Cooldown.

Covers:
- All 24 Windows Web Browsers (16 Chromium + 8 Gecko/Independent)
- Distracting native Windows games, game launchers, entertainment apps & Level 2 chat clients
- Strict Level 1 (`-2` severe distractions) vs Level 2 (`-1` & `-2` deep work strict mode)
- Safe exemptions for `LifeAnalytics.exe`, `focustime_blocked=1` Shield redirects,
  `deep-work-time` dashboard, and Google / Bing / DuckDuckGo search queries
- Edge zero-width-space (`" - Microsoft\\u200b Edge"`) and multi-tab suffix stripping
- Non-locking 5.0-second grace cooldown after `"Quay về"` or `Esc`.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Iterable
from urllib.parse import parse_qsl, urlparse

# Exact Contract A / Contract C 24 Windows Browsers (lowercase .exe)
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
        "browser.exe",  # Yandex Browser
        "whale.exe",  # Naver Whale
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

ALL_WINDOWS_BROWSER_EXES: frozenset[str] = WINDOWS_CHROMIUM_BROWSERS | WINDOWS_GECKO_AND_OTHER_BROWSERS

SAFE_SEARCH_ROOT_DOMAINS: tuple[str, ...] = (
    "google.com",
    "google.com.vn",
    "bing.com",
    "duckduckgo.com",
)

MIXED_YOUTUBE_HOSTS: frozenset[str] = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    }
)

_WIN_YOUTUBE_VID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


def is_mixed_youtube_host(domain: str) -> bool:
    clean = (domain or "").strip().lower()
    return clean in MIXED_YOUTUBE_HOSTS


def extract_youtube_video_id(raw_url: str) -> str:
    """Extract canonical YouTube `video_id` from `watch?v=`, `youtu.be/`, `shorts/`, `live/`, or `embed/`."""
    trimmed = (raw_url or "").strip()
    if not trimmed:
        return ""
    candidate_url = trimmed if "://" in trimmed else f"https://{trimmed}"
    try:
        parsed = urlparse(candidate_url)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower().rstrip(".")
    bare = host[4:] if host.startswith("www.") else host
    if not (bare == "youtube.com" or bare.endswith(".youtube.com") or bare == "youtu.be"):
        return ""

    segments = [s for s in (parsed.path or "").split("/") if s]
    cand = ""
    if bare == "youtu.be" and segments:
        cand = segments[1] if (segments[0].lower() == "shorts" and len(segments) >= 2) else segments[0]
    else:
        for k, v in parse_qsl(parsed.query, keep_blank_values=False):
            if k.lower() == "v" and v.strip():
                cand = v.strip()
                break
        if not cand and len(segments) >= 2 and segments[0].lower() in {"shorts", "live", "embed", "v"}:
            cand = segments[1]

    return cand if (cand and _WIN_YOUTUBE_VID_RE.match(cand)) else ""

_SELF_EXES: frozenset[str] = frozenset(
    {
        "lifeanalytics.exe",
        "lifeanalytics",
    }
)

_BROWSER_SUFFIX_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Microsoft Edge often inserts U+200B zero-width space and profile / tab count suffixes
    re.compile(r"\s+and\s+\d+\s+more\s+pages?\s*-\s*.*microsoft[\u200b\s]*edge.*$", re.IGNORECASE),
    re.compile(r"\s*-\s*(?:personal|work|profile\s*\d+|inprivate)\s*-\s*microsoft[\u200b\s]*edge.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*microsoft[\u200b\s]*edge.*$", re.IGNORECASE),
    re.compile(r"\s*-\s*audio\s+playing\s*-\s*google\s+chrome.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*google\s+chrome.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*brave(?:\s+browser)?.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*mozilla\s+firefox.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*firefox(?:\s+developer\s+edition|\s+nightly)?.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*zen(?:\s+browser)?.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*waterfox.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*librewolf.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*floorp.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*pale\s+moon.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*seamonkey.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*duckduckgo.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*vivaldi.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*opera(?:\s+gx)?.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*arc.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*chromium.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*yandex[\s\w]*browser.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*naver\s+whale.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*thorium.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*cent\s*browser.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*iridium.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*maxthon.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*sidekick.*$", re.IGNORECASE),
    re.compile(r"\s*[-\u2013\u2014]\s*comet.*$", re.IGNORECASE),
)


def normalize_exe_name(raw_exe: str) -> str:
    clean = raw_exe.strip().replace("/", "\\").split("\\")[-1].lower()
    return clean


def is_windows_browser_exe(exe_name: str) -> bool:
    clean = normalize_exe_name(exe_name)
    if not clean:
        return False
    if clean in ALL_WINDOWS_BROWSER_EXES:
        return True
    if not clean.endswith(".exe") and f"{clean}.exe" in ALL_WINDOWS_BROWSER_EXES:
        return True
    return False


def is_safe_search_or_shield_domain(
    domain: str,
    url: str = "",
    dashboard_host: str = "deep-work-time.streamlit.app",
    safe_return_host: str = "google.com",
) -> bool:
    dom = domain.strip().lower()
    if dom.startswith("www."):
        dom = dom[4:]
    url_low = url.strip().lower()
    if "focustime_blocked=1" in url_low:
        return True
    if dom in {"127.0.0.1", "localhost", "::1"}:
        return True

    dash = dashboard_host.strip().lower()
    if dash.startswith("www."):
        dash = dash[4:]
    if dash and (dom == dash or dom.endswith(f".{dash}")):
        return True

    safe = safe_return_host.strip().lower()
    if safe.startswith("www."):
        safe = safe[4:]
    if safe and (dom == safe or dom.endswith(f".{safe}")):
        return True

    for root in SAFE_SEARCH_ROOT_DOMAINS:
        if dom == root or dom.endswith(f".{root}"):
            return True
    return False


def infer_windows_browser_context_from_title(
    raw_title: str,
    dashboard_host: str = "deep-work-time.streamlit.app",
) -> tuple[str, str]:
    """
    Strip browser chrome suffixes (including Edge `\\u200b`) and infer known domain context.
    Exempts FocusTime Shield & Search Engine query titles before checking distractor keywords.
    """
    if not raw_title or not raw_title.strip():
        return "", ""

    cleaned = raw_title.replace("\u200b", " ")
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    for pat in _BROWSER_SUFFIX_PATTERNS:
        cleaned = pat.sub("", cleaned).strip()

    low = cleaned.lower()
    dash = (dashboard_host or "deep-work-time.streamlit.app").strip().lower()

    # 1. Own FocusTime Shield MUST win over blocked domain substrings in title
    shield_markers = (
        "deep-work-time",
        "hyper focus",
        "đã giữ nhịp",
        "đã giữ mạch",
        "focustime_blocked",
    )
    if any(m in low for m in shield_markers):
        return cleaned, dash

    # 2. Safe Search Engine result titles (e.g., "facebook - Google Search", "tiktok - Bing")
    if any(
        m in low
        for m in (
            "- google search",
            "tìm trên google",
            "tìm kiếm trên google",
            "- google tìm kiếm",
            "google search",
        )
    ) or low.endswith(" - google"):
        return cleaned, "google.com"
    if (
        any(m in low for m in ("- bing", "- tìm trên bing", "- microsoft bing", "- search -"))
        or low.endswith("- search")
    ) and ("bing" in raw_title.lower() or "edge" in raw_title.lower()):
        return cleaned, "bing.com"
    if any(m in low for m in ("at duckduckgo", "- duckduckgo")):
        return cleaned, "duckduckgo.com"

    # 3. GitHub PRs/Issues (even for repos named LifeAnalytics) before local portal fallback
    if any(m in low for m in ("github", "pull request", "issues ·")):
        return cleaned, "github.com"
    if "lifeanalytics" in low:
        return cleaned, "localhost"

    # 3. Productive & distracting domain markers
    domain_hints: tuple[tuple[tuple[str, ...], str], ...] = (
        (("google docs", "google tài liệu"), "docs.google.com"),
        (("youtube shorts", "#shorts"), "youtube.com/shorts"),
        (("- youtube", "youtube"), "youtube.com"),
        (("github", "pull request", "issues ·"), "github.com"),
        (("chatgpt",), "chatgpt.com"),
        (("claude",), "claude.ai"),
        (("coursera",), "coursera.org"),
        (("quizlet",), "quizlet.com"),
        (("leetcode",), "leetcode.com"),
        (("kaggle",), "kaggle.com"),
        (("stack overflow", "stackoverflow"), "stackoverflow.com"),
        (("facebook",), "facebook.com"),
        (("tiktok",), "tiktok.com"),
        (("instagram",), "instagram.com"),
        (("threads",), "threads.net"),
        (("chess.com", "play chess"), "chess.com"),
        (("lichess",), "lichess.org"),
        (("netflix",), "netflix.com"),
        (("reddit",), "reddit.com"),
        (("twitch",), "twitch.tv"),
        (("discord",), "discord.com"),
        (("telegram",), "web.telegram.org"),
        (("whatsapp",), "web.whatsapp.com"),
        (("zalo",), "chat.zalo.me"),
        (("messenger",), "messenger.com"),
    )
    for markers, dom in domain_hints:
        if any(m in low for m in markers):
            return cleaned, dom

    return cleaned, ""


class GraceCooldownGate:
    """Deterministic non-locking grace cooldown (default 5.0s after `Esc` or `Quay về`)."""

    DEFAULT_SECONDS: float = 5.0

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._until: float = 0.0

    def mark(self, seconds: float = DEFAULT_SECONDS) -> float:
        self._until = self._clock() + max(0.0, float(seconds))
        return self._until

    def clear(self) -> None:
        self._until = 0.0

    def is_active(self) -> bool:
        return self._clock() < self._until

    def remaining_seconds(self) -> float:
        return max(0.0, self._until - self._clock())


class WindowsHyperFocusRules:
    """
    Windows 10/11 2-Level Hyper-Focus Rule Engine.
    - Level 1 (`block_level == 1`): Severe `-2` social media, video shorts, entertainment & PC games.
    - Level 2 (`block_level >= 2`): Strict Deep Work mode — adds `-1` chat/messaging apps & domains.
    """

    LEVEL1_DOMAINS: tuple[str, ...] = (
        "facebook.com",
        "fb.com",
        "fb.watch",
        "fb.gg",
        "m.facebook.com",
        "web.facebook.com",
        "tiktok.com",
        "instagram.com",
        "threads.net",
        "x.com",
        "twitter.com",
        "reddit.com",
        "netflix.com",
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
    )

    LEVEL1_NATIVE_GAME_AND_ENTERTAINMENT_EXES: frozenset[str] = frozenset(
        {
            "steam.exe",
            "steamwebhelper.exe",
            "epicgameslauncher.exe",
            "riotclientservices.exe",
            "riotclientux.exe",
            "leagueclient.exe",
            "leagueclientux.exe",
            "league of legends.exe",
            "valorant.exe",
            "valorant-win64-shipping.exe",
            "robloxplayerbeta.exe",
            "windows10universal.exe",
            "genshinimpact.exe",
            "yuanshen.exe",
            "starrail.exe",
            "cs2.exe",
            "dota2.exe",
            "minecraft.exe",
            "minecraft.windows.exe",
            "battle.net.exe",
            "overwatch.exe",
            "fortniteclient-win64-shipping.exe",
            "eadesktop.exe",
            "ea desktop.exe",
            "playnite.desktopapp.exe",
            "galaxyclient.exe",
            "ubisoftconnect.exe",
            "geforcenow.exe",
            "netflix.exe",
            "tiktok.exe",
            "twitch.exe",
            "chess.exe",
        }
    )

    LEVEL1_NATIVE_APP_KEYWORDS: tuple[str, ...] = (
        "steam",
        "epic games",
        "riot client",
        "league of legends",
        "valorant",
        "roblox",
        "genshin impact",
        "honkai: star rail",
        "counter-strike",
        "dota 2",
        "minecraft",
        "battle.net",
        "geforce now",
        "xbox game",
        "netflix",
        "tiktok",
        "chess",
    )

    LEVEL1_TITLE_MARKERS: tuple[str, ...] = (
        "facebook",
        "tiktok",
        "instagram",
        "threads",
        "netflix",
        "9gag",
        "chess.com",
        "lichess",
        "youtube shorts",
        "#shorts",
    )

    LEVEL2_COMM_DOMAINS: tuple[str, ...] = (
        "messenger.com",
        "chat.zalo.me",
        "zalo.me",
        "web.telegram.org",
        "telegram.org",
        "discord.com",
        "web.whatsapp.com",
        "whatsapp.com",
        "teams.microsoft.com",
        "app.slack.com",
        "slack.com",
    )

    LEVEL2_COMM_EXES: frozenset[str] = frozenset(
        {
            "discord.exe",
            "telegram.exe",
            "zalo.exe",
            "whatsapp.exe",
            "messenger.exe",
            "slack.exe",
            "ms-teams.exe",
            "teams.exe",
            "skype.exe",
            "viber.exe",
            "line.exe",
        }
    )

    LEVEL2_COMM_APP_KEYWORDS: tuple[str, ...] = (
        "discord",
        "telegram",
        "zalo",
        "whatsapp",
        "messenger",
        "microsoft teams",
        "slack",
        "skype",
        "viber",
    )

    LEVEL2_TITLE_MARKERS: tuple[str, ...] = (
        "discord",
        "telegram",
        "zalo",
        "whatsapp",
        "messenger",
    )

    @staticmethod
    def _field(obs: Any, name: str, default: str = "") -> str:
        if isinstance(obs, dict):
            val = obs.get(name, default)
        else:
            val = getattr(obs, name, default)
        return str(val or "").strip()

    @classmethod
    def match_blocked_target(
        cls,
        obs: Any,
        block_level: int = 1,
        extra_domains: Iterable[str] = (),
        extra_apps: Iterable[str] = (),
        dynamic_targets: Iterable[str] = (),
        dashboard_host: str = "deep-work-time.streamlit.app",
        safe_return_host: str = "google.com",
    ) -> str | None:
        """
        Evaluate a `WindowsWindowObservation` / `NativeWindowsObservation` / dict snapshot.
        Returns the matched domain or app name when blocked, or `None` when allowed/exempt.
        """
        app_name = cls._field(obs, "app_name")
        exe_name = normalize_exe_name(cls._field(obs, "exe_name") or cls._field(obs, "bundle_id"))
        bundle_id = cls._field(obs, "bundle_id")
        app_category = cls._field(obs, "app_category").lower()
        raw_domain = cls._field(obs, "domain").lower()
        if raw_domain.startswith("www."):
            raw_domain = raw_domain[4:]
        window_title = cls._field(obs, "window_title")
        url = cls._field(obs, "url")

        app_low = app_name.lower()
        bundle_low = bundle_id.lower()
        title_low = window_title.lower()
        url_low = url.lower()

        # 0. Never block LifeAnalytics itself
        if (
            bundle_id == "io.hungdata.LifeAnalytics"
            or exe_name in _SELF_EXES
            or app_low == "lifeanalytics"
        ):
            return None

        # Never loop on Shield card titles, Deep Work portal, or Safe Search domains
        if (
            is_safe_search_or_shield_domain(
                raw_domain,
                url=url,
                dashboard_host=dashboard_host,
                safe_return_host=safe_return_host,
            )
            or "lifeanalytics" in title_low
            or "deep-work-time" in title_low
            or "hyper focus đang bật" in title_low
            or "đã giữ nhịp" in title_low
            or "đã giữ mạch" in title_low
        ):
            return None

        is_browser = is_windows_browser_exe(exe_name) or is_windows_browser_exe(bundle_low)
        dyn_set = {str(t).strip().lower() for t in dynamic_targets if str(t).strip()}

        # If browser domain wasn't extracted by UIA yet, infer from title so safe search & shield stay exempt
        effective_domain = raw_domain
        clean_browser_title = window_title
        if is_browser and not effective_domain and window_title:
            clean_browser_title, inferred_dom = infer_windows_browser_context_from_title(
                window_title,
                dashboard_host=dashboard_host,
            )
            if inferred_dom:
                if is_safe_search_or_shield_domain(
                    inferred_dom,
                    url=url,
                    dashboard_host=dashboard_host,
                    safe_return_host=safe_return_host,
                ):
                    return None
                effective_domain = inferred_dom

        # 1. Native Windows Desktop Apps & Games (non-browser executables)
        if not is_browser:
            is_known_comm_exe = exe_name in cls.LEVEL2_COMM_EXES or any(
                kw in app_low for kw in cls.LEVEL2_COMM_APP_KEYWORDS
            )

            # Custom extra_apps & dynamic targets always apply
            for custom_app in extra_apps:
                ca = str(custom_app or "").strip().lower()
                if not ca:
                    continue
                # Keep default Level-2 comm apps exempt at Level 1 unless dynamic or Level 2
                if block_level < 2 and is_known_comm_exe and ca in cls.LEVEL2_COMM_APP_KEYWORDS:
                    continue
                if app_low == ca or exe_name == ca or ca in app_low or (exe_name and ca in exe_name):
                    return app_name or exe_name

            if (app_low and app_low in dyn_set) or (exe_name and exe_name in dyn_set):
                return app_name or exe_name

            if not is_known_comm_exe:
                if "game" in app_category or "entertainment" in app_category:
                    return app_name or exe_name or "Windows Game"
                if exe_name in cls.LEVEL1_NATIVE_GAME_AND_ENTERTAINMENT_EXES:
                    return app_name or exe_name
                for kw in cls.LEVEL1_NATIVE_APP_KEYWORDS:
                    if kw in app_low or (exe_name and kw in exe_name):
                        return app_name or exe_name

            if block_level >= 2:
                if is_known_comm_exe or "windows.category.communication" in app_category:
                    return app_name or exe_name

            return None

        # 2. Web & Browser Distractions (24 Windows Browsers)
        if (
            "youtube.com/shorts" in url_low
            or "youtu.be/shorts" in url_low
            or effective_domain == "youtube.com/shorts"
        ):
            return "youtube.com/shorts"
        if effective_domain == "gaming.youtube.com" or "gaming.youtube.com" in url_low:
            return "gaming.youtube.com"

        if is_mixed_youtube_host(effective_domain):
            clean_low = clean_browser_title.lower()
            if "#shorts" in clean_low or "youtube shorts" in clean_low:
                return "youtube.com/shorts"
            vid = extract_youtube_video_id(url)
            if vid:
                vid_low = vid.lower()
                custom_vid_hit = any(
                    (
                        not is_mixed_youtube_host(str(ed or "").strip().lower())
                        and vid_low in str(ed or "").strip().lower()
                    )
                    for ed in extra_domains
                    if str(ed or "").strip()
                )
                if f"yt:v:{vid_low}" in dyn_set or custom_vid_hit:
                    return f"youtube.com/watch?v={vid}"
            elif clean_low and f"yt:t:{clean_low}" in dyn_set:
                return "YouTube (Game / Giải trí)"

            yt_study_markers = (
                "lộ trình", "toán", "giải tích", "vi phân", "tích phân", "đạo hàm", "ma trận",
                "jacobian", "định thức", "vector", "phương trình", "đại số", "rời rạc", "xác suất",
                "thống kê", "vật lý", "hóa học", "sinh học", "lập trình", "thuật toán", "cấu trúc dữ liệu",
                "python", "javascript", "typescript", "java", "c++", "c#", "sql", "docker", "fastapi",
                "react", "bài giảng", "giáo trình", "khóa học", "khoá học", "ôn thi", "luyện thi",
                "giải đề", "chữa đề", "ielts", "toeic", "jlpt", "hsk", "lecture", "tutorial", "course",
                "study with me", "pomodoro", "unity", "unreal", "drone", "arduino",
            )
            yt_game_ent_markers = (
                "valorant", "league of legends", "liên minh", "lmht", "liên quân", "pubg", "free fire",
                "genshin", "honkai", "minecraft", "roblox", "cs:go", "counter-strike", "dota 2",
                "elden ring", "wukong", "fc online", "fifa", "gameplay", "walkthrough", "leo rank",
                "thách đấu", "stream game", "livestream game", "trực tiếp game", "chơi game",
                "mixigaming", "độ mixi", "cris devil gamer", "official mv", "music video", "karaoke",
                "nhạc remix", "vinahouse", "rap việt", "anh trai say hi", "2 ngày 1 đêm", "running man",
                "phim hài", "danh hài", "thách thức danh hài", "faptv", "ghiền mì gõ", "gameshow",
                "game show", "sân khấu hài", "tiểu phẩm hài", "clip hài", "video hài", "sitcom",
                "web drama", "review phim", "tóm tắt phim", "tấu hài", "hài kịch", "hài độc thoại",
                "funny clip", "prank", "troll", "mukbang", "showbiz", "drama", "hóng biến",
            )
            has_study = any(s in clean_low for s in yt_study_markers)
            has_ent = any(g in clean_low for g in yt_game_ent_markers)
            if has_ent and not has_study:
                return f"youtube.com/watch?v={vid}" if vid else "YouTube (Game / Giải trí)"
            return None

        all_l1_domains = set(cls.LEVEL1_DOMAINS)
        for ed in extra_domains:
            clean_ed = str(ed or "").strip().lower()
            if clean_ed.startswith("www."):
                clean_ed = clean_ed[4:]
            if clean_ed and not is_mixed_youtube_host(clean_ed) and not clean_ed.startswith("yt:"):
                all_l1_domains.add(clean_ed)
        for dt in dyn_set:
            clean_dt = dt[4:] if dt.startswith("www.") else dt
            if (
                clean_dt
                and not is_mixed_youtube_host(clean_dt)
                and not clean_dt.startswith("yt:")
                and not is_safe_search_or_shield_domain(
                    clean_dt,
                    dashboard_host=dashboard_host,
                    safe_return_host=safe_return_host,
                )
            ):
                all_l1_domains.add(clean_dt)

        if effective_domain:
            for bd in all_l1_domains:
                if effective_domain == bd or effective_domain.endswith(f".{bd}"):
                    return effective_domain

        if not effective_domain:
            clean_low = clean_browser_title.lower()
            for marker in cls.LEVEL1_TITLE_MARKERS:
                if marker in clean_low:
                    display_app = app_name or exe_name or "Browser"
                    return f"{display_app} ({marker.title()})"

        # 3. Strict Level 2: Messaging & Communication Sites
        if block_level >= 2:
            if effective_domain:
                for cd in cls.LEVEL2_COMM_DOMAINS:
                    if effective_domain == cd or effective_domain.endswith(f".{cd}"):
                        return effective_domain
            else:
                clean_low = clean_browser_title.lower()
                for marker in cls.LEVEL2_TITLE_MARKERS:
                    if marker in clean_low:
                        display_app = app_name or exe_name or "Browser"
                        return f"{display_app} ({marker.title()})"

        return None
