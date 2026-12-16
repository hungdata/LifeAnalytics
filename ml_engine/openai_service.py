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
import sys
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
    "EpicGamesLauncher",
    "Riot Client",
    "RiotClientServices",
    "Valorant",
    "League of Legends",
    "LeagueClient",
    "Counter-Strike 2",
    "Genshin Impact",
    "GenshinImpact",
    "Roblox",
    "Minecraft",
    "Battle.net",
    "GeForceNOW",
    "Ubisoft Connect",
    "GOG Galaxy",
    "Apple Arcade",
    "TV",
]

WINDOWS_BROWSER_EXES: frozenset[str] = frozenset(
    {
        # 16 Chromium-family Windows browsers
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
        # 8 Gecko & independent Windows browsers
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

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_OPENAI_KEY_RE = re.compile(r"sk-[A-Za-z0-9_-]{12,}")
_URL_RE = re.compile(r"https?://[^\s]+")
_WINDOWS_USER_PATH_RE = re.compile(
    r"(?i)(?:"
    r"(?<![A-Za-z0-9])(?:\\\\[?.]\\)?[a-z]:[\\/]users[\\/]"
    r"|\\\\[^\\/\s\"']+[\\/](?:[a-z]\$[\\/])?users[\\/]"
    r"|\\device\\harddiskvolume\d+\\users\\"
    r")[^\\/\s\"':;|<>?*]+[\\/]?"
)
_SECRET_PARAMS = {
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

_PLUS_2_EXACT_APPS = {
    "code",
    "code.exe",
    "devenv",
    "devenv.exe",
    "cmd",
    "cmd.exe",
    "command prompt",
    "wsl",
    "wsl.exe",
    "pwsh",
    "pwsh.exe",
    "powershell",
    "powershell.exe",
    "powershell_ise",
    "powershell_ise.exe",
    "windowsterminal",
    "windowsterminal.exe",
    "wt",
    "wt.exe",
    "ssms",
    "ssms.exe",
    "cursor",
    "cursor.exe",
    "windsurf",
    "windsurf.exe",
    "vim",
    "vim.exe",
    "nvim",
    "nvim.exe",
}

_PLUS_2_APPS = (
    "visual studio code",
    "vscode",
    "code.exe",
    "visual studio",
    "devenv",
    "cursor",
    "windsurf",
    "antigravity",
    "pycharm",
    "intellij",
    "idea64",
    "webstorm",
    "goland",
    "clion",
    "rustrover",
    "rider",
    "phpstorm",
    "rubymine",
    "xcode",
    "android studio",
    "studio64",
    "windowsterminal",
    "windows terminal",
    "powershell",
    "pwsh",
    "wsl.exe",
    "ubuntu.exe",
    "mintty",
    "git-bash",
    "git bash",
    "conhost",
    "terminal",
    "iterm",
    "iterm2",
    "warp",
    "alacritty",
    "kitty",
    "wezterm",
    "hyper",
    "ssms",
    "sql server management studio",
    "azuredatastudio",
    "azure data studio",
    "dbeaver",
    "datagrip",
    "pgadmin",
    "postman",
    "insomnia",
    "docker desktop",
    "jupyter",
    "neovim",
    "gvim",
    "notepad++",
    "sublime_text",
    "sublime text",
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
    "cấu trúc dữ liệu",
    "data structure",
    "lập trình",
    "python",
    "javascript",
    "typescript",
    "golang",
    "rust",
    "java",
    "c++",
    "fastapi",
    "django",
    "nodejs",
    "node.js",
    "nextjs",
    "next.js",
    "sql",
    "postgresql",
    "mongodb",
    "docker",
    "kubernetes",
    "linux",
    "react",
    "flutter",
    "system design",
    "kiến trúc hệ thống",
    "machine learning",
    "deep learning",
    "neural network",
    "trí tuệ nhân tạo",
    "artificial intelligence",
    "data science",
    "khoa học dữ liệu",
    "linear algebra",
    "đại số tuyến tính",
    "calculus",
    "giải tích",
    "vi phân",
    "tích phân",
    "đạo hàm",
    "ma trận",
    "jacobian",
    "định thức",
    "không gian vector",
    "vector",
    "phương trình",
    "chuỗi số",
    "biến đổi",
    "định lý",
    "hàm số",
    "cực trị",
    "lượng giác",
    "logarit",
    "số phức",
    "tổ hợp",
    "đồ thị",
    "toán cao cấp",
    "toán rời rạc",
    "xác suất",
    "thống kê",
    "vật lý",
    "physics",
    "hóa học",
    "hoá học",
    "chemistry",
    "sinh học",
    "biology",
    "kinh tế vi mô",
    "kinh tế vĩ mô",
    "ielts",
    "toeic",
    "toefl",
    "jlpt",
    "hsk",
    "topik",
    "học tiếng anh",
    "học tiếng nhật",
    "học tiếng trung",
    "ngữ pháp",
    "giải đề",
    "chữa đề",
    "luyện thi",
    "lecture",
    "bài giảng",
    "giáo trình",
    "khóa học",
    "khoá học",
    "full course",
    "crash course",
    "ôn thi",
    "seminar",
    "documentation",
    "pull request",
    "commit",
    "debug",
)

YOUTUBE_MIXED_DOMAINS: frozenset[str] = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    }
)

_YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")

_YOUTUBE_GAMEDEV_SIGNALS: tuple[str, ...] = (
    "unity",
    "unreal engine",
    "godot",
    "pygame",
    "gamedev",
    "game development",
    "game engine",
    "lập trình game",
    "làm game",
    "thiết kế game",
    "c# unity",
    "shader",
    "opengl",
    "vulkan",
    "directx",
    "blender tutorial",
    "reinforcement learning",
)

_YOUTUBE_STUDY_CODING_SIGNALS: tuple[str, ...] = (
    "algorithm",
    "algorithms",
    "thuật toán",
    "cấu trúc dữ liệu",
    "data structure",
    "data structures",
    "lập trình",
    "programming",
    "coding",
    "software engineering",
    "system design",
    "kiến trúc hệ thống",
    "python",
    "javascript",
    "typescript",
    "golang",
    "rust",
    "swift",
    "kotlin",
    "c++",
    "c#",
    "sql",
    "postgresql",
    "mysql",
    "mongodb",
    "redis",
    "docker",
    "kubernetes",
    "devops",
    "aws",
    "linux",
    "git",
    "github",
    "fastapi",
    "django",
    "flask",
    "spring boot",
    "nodejs",
    "node.js",
    "react",
    "nextjs",
    "next.js",
    "vuejs",
    "angular",
    "flutter",
    "machine learning",
    "deep learning",
    "neural network",
    "transformer",
    "llm",
    "artificial intelligence",
    "trí tuệ nhân tạo",
    "data science",
    "khoa học dữ liệu",
    "data engineer",
    "cybersecurity",
    "an toàn thông tin",
    "mạng máy tính",
    "hệ điều hành",
    "operating system",
    "cơ sở dữ liệu",
    "leetcode",
    "hackerrank",
    "codeforces",
    "cs50",
    "freecodecamp",
    "fireship",
    "f8 official",
    "howkteam",
    "28tech",
    "computerphile",
    "andrej karpathy",
    "sentdex",
)

_YOUTUBE_STUDY_EDUCATION_SIGNALS: tuple[str, ...] = (
    "lecture",
    "lectures",
    "bài giảng",
    "giáo trình",
    "khóa học",
    "khoá học",
    "chuyên đề",
    "ôn thi",
    "luyện thi",
    "giải đề",
    "chữa đề",
    "đề thi",
    "hướng dẫn giải",
    "full course",
    "crash course",
    "tutorial",
    "lesson",
    "seminar",
    "workshop",
    "masterclass",
    "linear algebra",
    "đại số tuyến tính",
    "calculus",
    "giải tích",
    "vi phân",
    "tích phân",
    "đạo hàm",
    "ma trận",
    "jacobian",
    "định thức",
    "không gian vector",
    "vector",
    "phương trình",
    "chuỗi số",
    "biến đổi",
    "định lý",
    "hàm số",
    "cực trị",
    "lượng giác",
    "logarit",
    "số phức",
    "tổ hợp",
    "đồ thị",
    "toán cao cấp",
    "toán rời rạc",
    "discrete math",
    "lộ trình",
    "toán học",
    "tự học",
    "drone",
    "arduino",
    "esp32",
    "raspberry pi",
    "robotics",
    "iot",
    "xác suất",
    "thống kê",
    "probability",
    "statistics",
    "kinh tế lượng",
    "econometrics",
    "vật lý",
    "physics",
    "hóa học",
    "hoá học",
    "chemistry",
    "sinh học",
    "biology",
    "giải phẫu",
    "y khoa",
    "kinh tế vi mô",
    "kinh tế vĩ mô",
    "microeconomics",
    "macroeconomics",
    "kế toán",
    "tài chính doanh nghiệp",
    "triết học",
    "lịch sử thế giới",
    "lịch sử việt nam",
    "địa lý",
    "ngữ văn",
    "ielts",
    "toeic",
    "toefl",
    "jlpt",
    "hsk",
    "topik",
    "sat",
    "gre",
    "gmat",
    "học tiếng anh",
    "tiếng anh giao tiếp",
    "học tiếng nhật",
    "học tiếng trung",
    "học tiếng hàn",
    "ngữ pháp",
    "từ vựng",
    "vocabulary",
    "grammar",
    "listening practice",
    "reading comprehension",
    "mit opencourseware",
    "stanford",
    "harvard",
    "coursera",
    "udemy",
    "edx",
    "khan academy",
    "3blue1brown",
    "veritasium",
    "ted-ed",
    "numberphile",
    "statquest",
    "hocmai",
    "vietjack",
    "vuihoc",
    "tuyensinh247",
)

_YOUTUBE_STUDY_AMBIENCE_SIGNALS: tuple[str, ...] = (
    "study with me",
    "pomodoro",
    "lofi study",
    "beats to relax/study",
    "study music",
    "focus music",
    "deep work music",
    "nhạc học bài",
    "nhạc tập trung",
    "nhạc không lời học tập",
)

_YOUTUBE_GAMING_ENTERTAINMENT_SIGNALS: tuple[str, ...] = (
    "valorant",
    "league of legends",
    "liên minh huyền thoại",
    "lmht",
    "liên quân",
    "arena of valor",
    "tốc chiến",
    "wild rift",
    "pubg",
    "free fire",
    "genshin impact",
    "genshin",
    "honkai",
    "star rail",
    "wuthering waves",
    "zenless zone zero",
    "minecraft",
    "roblox",
    "cs2",
    "cs:go",
    "counter-strike",
    "dota 2",
    "dota2",
    "elden ring",
    "black myth",
    "wukong",
    "gta 5",
    "gta v",
    "gta vi",
    "fc online",
    "fifa",
    "tft",
    "đấu trường chân lý",
    "fortnite",
    "apex legends",
    "overwatch",
    "call of duty",
    "warzone",
    "clash royale",
    "clash of clans",
    "brawl stars",
    "play together",
    "mobile legends",
    "mlbb",
    "naraka",
    "gameplay",
    "walkthrough",
    "playthrough",
    "let's play",
    "lets play",
    "speedrun",
    "leo rank",
    "thách đấu",
    "highlight game",
    "montage",
    "stream game",
    "livestream game",
    "trực tiếp game",
    "chơi game",
    "gacha",
    "roll banner",
    "esports",
    "chung kết thế giới",
    "cktg",
    "lck",
    "lpl",
    "vcs",
    "vct",
    "mixigaming",
    "độ mixi",
    "cris devil gamer",
    "thầy giáo ba",
    "official mv",
    "music video",
    "official music video",
    "karaoke",
    "nhạc remix",
    "vinahouse",
    "nonstop",
    "rap việt",
    "anh trai say hi",
    "anh trai vượt ngàn chông gai",
    "2 ngày 1 đêm",
    "running man",
    "phim hài",
    "danh hài",
    "thách thức danh hài",
    "faptv",
    "ghiền mì gõ",
    "kem xôi",
    "gameshow",
    "game show",
    "sân khấu hài",
    "tiểu phẩm hài",
    "clip hài",
    "video hài",
    "hài tết",
    "hài hước",
    "nhịn cười",
    "cười xỉu",
    "sitcom",
    "web drama",
    "nhạc chế",
    "parody",
    "trấn thành",
    "trường giang",
    "việt hương",
    "hoài linh",
    "lê dương bảo lâm",
    "mạc văn khoa",
    "huỳnh phương",
    "thái vũ",
    "vinh râu",
    "phim hành động",
    "phim ngôn tình",
    "phim chiếu rạp",
    "review phim",
    "tóm tắt phim",
    "tấu hài",
    "hài kịch",
    "hài độc thoại",
    "funny clip",
    "funny moments",
    "try not to laugh",
    "prank",
    "troll",
    "mukbang",
    "asmr eating",
    "showbiz",
    "drama",
    "scandal",
    "hóng biến",
    "tiktok dance",
    "tiktok compilation",
    "reaction video",
)

_SHORT_WORD_BOUNDARY_SIGNALS: frozenset[str] = frozenset(
    {
        "c#",
        "c++",
        "sql",
        "git",
        "aws",
        "llm",
        "sat",
        "gre",
        "hsk",
        "cs2",
        "tft",
        "lck",
        "lpl",
        "vcs",
        "vct",
        "f8",
    }
)

_YOUTUBE_OEMBED_CACHE: dict[str, dict[str, str]] = {}
_YOUTUBE_OEMBED_LOCK = threading.Lock()
_MAX_YOUTUBE_OEMBED_CACHE = 2048

_PLUS_1_EXACT_APPS = {
    "teams",
    "teams.exe",
    "ms-teams",
    "ms-teams.exe",
    "msteams",
    "msteams.exe",
    "winword",
    "winword.exe",
    "excel",
    "excel.exe",
    "powerpnt",
    "powerpnt.exe",
    "onenote",
    "onenote.exe",
    "onenotem.exe",
    "outlook",
    "outlook.exe",
    "olk",
    "olk.exe",
}

_PLUS_1_MARKERS = (
    "lifeanalytics",
    "localhost:8501",
    "127.0.0.1:8501",
    "localhost:8000",
    "127.0.0.1:8000",
    "notion",
    "obsidian",
    "preview",
    "acrobat",
    "acrord32",
    "notes",
    "onenote",
    "linear",
    "jira",
    "docs.google.com",
    "google docs",
    "sheets",
    "slides",
    "stackoverflow.com",
    "stack overflow",
    "slack",
    "microsoft teams",
    "ms-teams",
    "msteams",
    "teams.exe",
    "teams.microsoft.com",
    "zoom",
    "anki",
    "winword",
    "word",
    "excel",
    "powerpnt",
    "powerpoint",
    "outlook",
    "olk.exe",
)

_SAFE_SEARCH_DOMAINS = (
    "google.com",
    "google.com.vn",
    "duckduckgo.com",
    "bing.com",
)

_MINUS_2_GAME_APPS = {
    "chess",
    "tv",
    "steam",
    "steam.exe",
    "steamwebhelper",
    "steamwebhelper.exe",
    "epic games launcher",
    "epicgameslauncher",
    "epicgameslauncher.exe",
    "riot client",
    "riotclient",
    "riotclient.exe",
    "riotclientservices",
    "riotclientservices.exe",
    "riotclientux",
    "riotclientux.exe",
    "valorant",
    "valorant.exe",
    "valorant-win64-shipping",
    "valorant-win64-shipping.exe",
    "league of legends",
    "league of legends.exe",
    "leagueclient",
    "leagueclient.exe",
    "leagueclientux",
    "leagueclientux.exe",
    "roblox",
    "robloxplayerbeta",
    "robloxplayerbeta.exe",
    "cs2",
    "cs2.exe",
    "counter-strike 2",
    "genshin",
    "genshin impact",
    "genshinimpact",
    "genshinimpact.exe",
    "starrail",
    "starrail.exe",
    "zenlesszonezero",
    "zenlesszonezero.exe",
    "minecraft",
    "minecraft.windows",
    "minecraft.windows.exe",
    "battle.net",
    "battle.net.exe",
    "geforcenow",
    "geforcenow.exe",
    "ubisoft connect",
    "upc",
    "upc.exe",
    "gog galaxy",
    "galaxyclient",
    "galaxyclient.exe",
    "apple arcade",
}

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
    "epicgameslauncher",
    "riotclient",
    "riot client",
    "roblox",
    "robloxplayerbeta",
    "minecraft",
    "battle.net",
    "geforcenow",
    "apple arcade",
    "valorant",
    "league of legends",
    "leagueclient",
    "counter-strike 2",
    "cs2.exe",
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
    "whatsapp",
    "vnexpress",
    "kenh14",
    "dantri",
    "tuoitre",
    "mua sắm",
    "du lịch",
)

_NEUTRAL_APPS = (
    "finder",
    "explorer",
    "file explorer",
    "windows explorer",
    "system settings",
    "systemsettings",
    "system preferences",
    "control panel",
    "activity monitor",
    "task manager",
    "taskmgr",
    "snipping tool",
    "snippingtool",
    "calendar",
    "rescuetime",
    "loginwindow",
    "lockapp",
    "logonui",
    "searchhost",
    "shellexperiencehost",
    "startmenuexperiencehost",
    "dwm.exe",
    "dock",
    "spotlight",
)

_BROWSERS = (
    "google chrome",
    "chrome",
    "safari",
    "brave browser",
    "brave",
    "arc",
    "microsoft edge",
    "msedge",
    "mozilla firefox",
    "firefox",
    "vivaldi",
    "opera gx",
    "opera_gx",
    "opera",
    "chromium",
    "yandex",
    "naver whale",
    "whale",
    "thorium",
    "cent browser",
    "centbrowser",
    "iridium",
    "maxthon",
    "sidekick",
    "comet",
    "zen browser",
    "waterfox",
    "librewolf",
    "floorp",
    "pale moon",
    "palemoon",
    "seamonkey",
    "duckduckgo",
)

_BLANK_BROWSER_TITLES = {
    "new tab",
    "tab mới",
    "start page",
    "speed dial",
    "about:blank",
    "about:newtab",
    "untitled",
    "google chrome",
    "safari",
    "microsoft edge",
    "mozilla firefox",
    "firefox",
    "brave",
    "vivaldi",
    "opera",
    "opera gx",
    "arc",
    "chromium",
    "yandex browser",
    "naver whale",
    "thorium",
    "cent browser",
    "iridium",
    "maxthon",
    "sidekick",
    "comet",
    "zen browser",
    "waterfox",
    "librewolf",
    "floorp",
    "pale moon",
    "seamonkey",
    "duckduckgo",
}


def _is_browser_app(app_l: str) -> bool:
    if not app_l:
        return False
    base_exe = app_l.rsplit("\\", 1)[-1].rsplit("/", 1)[-1].strip()
    if base_exe in WINDOWS_BROWSER_EXES or f"{base_exe}.exe" in WINDOWS_BROWSER_EXES:
        return True
    return any(b in app_l for b in _BROWSERS)


def scrub_prompt_pii(text: str) -> str:
    """Redact emails, Windows user paths, API keys, and sensitive URL tokens before OpenAI calls."""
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
    cleaned = _WINDOWS_USER_PATH_RE.sub(lambda _m: "C:\\Users\\[REDACTED_USER]\\", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    return _OPENAI_KEY_RE.sub("[REDACTED_API_KEY]", cleaned)


def _pack_classification(
    category: str,
    level: int,
    confidence: float,
    source: str = "rule_based",
    reason: str = "",
) -> dict[str, Any]:
    clamped = max(-2, min(2, int(level)))
    out: dict[str, Any] = {
        "category": category,
        "productivity_level": clamped,
        "level_label": LEVEL_LABELS[clamped],
        "weight": LEVEL_WEIGHTS[clamped],
        "confidence": round(float(confidence), 2),
        "source": source,
    }
    if reason:
        out["reason"] = reason
    return out


def _match_youtube_signal(text_low: str, signals: tuple[str, ...]) -> str:
    """Match phrase/keyword signals with word-boundary protection for short tokens (e.g. `cs2` vs `cs231n`)."""
    if not text_low:
        return ""
    for sig in signals:
        if sig in _SHORT_WORD_BOUNDARY_SIGNALS:
            pat = rf"(?<![a-z0-9]){re.escape(sig)}(?![a-z0-9])"
            if re.search(pat, text_low):
                return sig
        elif sig in text_low:
            return sig
    return ""


def _strip_youtube_title_chrome(raw_title: str) -> str:
    """Strip notification counts like `(3) ` and trailing ` - YouTube` / browser suffixes."""
    cleaned = _ZERO_WIDTH_RE.sub("", raw_title or "").strip()
    cleaned = re.sub(r"^\(\d+\)\s*", "", cleaned)
    cleaned = re.sub(
        r"\s*[-\u2013\u2014]\s*youtube(?:\s*[-\u2013\u2014].*)?$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned.strip()


def parse_youtube_link(url: str = "", domain: str = "", title: str = "") -> dict[str, Any]:
    """
    Parse any YouTube URL, domain, and tab title into structured link telemetry:
    extracts `video_id`, `playlist_id`, `search_query`, `is_shorts`, `is_gaming_subdomain`,
    `is_home_or_navigation`, `canonical_watch_url`, and per-video `dynamic_block_key`.
    """
    raw_u = (url or "").strip()
    dom_l = _ZERO_WIDTH_RE.sub("", (domain or "")).strip().lower()
    if dom_l.startswith("www."):
        dom_l = dom_l[4:]
    tit_l = _ZERO_WIDTH_RE.sub("", (title or "")).strip().lower()

    candidate_url = raw_u
    if candidate_url and "://" not in candidate_url and (
        candidate_url.lower().startswith(("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "gaming.youtube.com", "music.youtube.com"))
    ):
        candidate_url = f"https://{candidate_url}"

    host = ""
    path = ""
    query_map: dict[str, str] = {}
    if candidate_url:
        try:
            parsed = urlparse(candidate_url)
            host = (parsed.hostname or "").lower().rstrip(".")
            path = parsed.path or ""
            for k, v in parse_qsl(parsed.query, keep_blank_values=False):
                if k.lower() not in query_map:
                    query_map[k.lower()] = v.strip()
        except ValueError:
            host = ""

    bare_host = host[4:] if host.startswith("www.") else host
    eff_host = bare_host or dom_l

    is_yt_host = bool(
        eff_host in {"youtube.com", "m.youtube.com", "youtu.be", "gaming.youtube.com", "music.youtube.com"}
        or eff_host.endswith(".youtube.com")
    )
    is_yt_context = is_yt_host or ("youtube.com" in tit_l) or ("youtu.be" in tit_l) or tit_l.endswith("- youtube") or tit_l == "youtube"
    if not is_yt_context:
        return {
            "is_youtube": False,
            "host": eff_host,
            "video_id": "",
            "playlist_id": "",
            "search_query": "",
            "channel_handle": "",
            "is_shorts": False,
            "is_gaming_subdomain": False,
            "is_music_subdomain": False,
            "is_home_or_navigation": False,
            "canonical_watch_url": "",
            "dynamic_block_key": "",
        }

    path_low = path.lower()
    segments = [seg for seg in path.split("/") if seg]
    video_id = ""

    if eff_host == "youtu.be" and segments:
        first_seg = segments[0]
        if first_seg.lower() == "shorts" and len(segments) >= 2:
            cand_id = segments[1]
        else:
            cand_id = first_seg
        if _YOUTUBE_VIDEO_ID_RE.match(cand_id):
            video_id = cand_id
    else:
        if "v" in query_map and _YOUTUBE_VIDEO_ID_RE.match(query_map["v"]):
            video_id = query_map["v"]
        elif len(segments) >= 2 and segments[0].lower() in {"shorts", "live", "embed", "v"}:
            if _YOUTUBE_VIDEO_ID_RE.match(segments[1]):
                video_id = segments[1]

    is_shorts = bool(
        "/shorts/" in f"{path_low}/"
        or eff_host == "youtube.com/shorts"
        or "#shorts" in tit_l
        or "youtube shorts" in tit_l
    )
    is_gaming_sub = eff_host == "gaming.youtube.com"
    is_music_sub = eff_host == "music.youtube.com"
    playlist_id = query_map.get("list", "")
    search_query = query_map.get("search_query", "") or query_map.get("q", "")

    channel_handle = ""
    if segments:
        if segments[0].startswith("@"):
            channel_handle = segments[0]
        elif len(segments) >= 2 and segments[0].lower() in {"c", "channel", "user"}:
            channel_handle = segments[1]

    stripped_title = _strip_youtube_title_chrome(title).lower()
    nav_paths = {"", "/", "/feed/subscriptions", "/feed/history", "/feed/library", "/feed/you", "/playlist"}
    is_home_or_nav = bool(
        not is_shorts
        and not is_gaming_sub
        and not video_id
        and not search_query
        and (path_low in nav_paths or bool(channel_handle))
        and stripped_title in {"", "youtube", "trang chủ", "home", "subscriptions", "kênh đăng ký"}
    )

    canonical_url = (
        f"https://www.youtube.com/shorts/{video_id}"
        if (is_shorts and video_id)
        else (f"https://www.youtube.com/watch?v={video_id}" if video_id else sanitize_youtube_display_url(candidate_url))
    )
    dyn_key = f"yt:v:{video_id.lower()}" if video_id else ""

    return {
        "is_youtube": True,
        "host": eff_host or "youtube.com",
        "video_id": video_id,
        "playlist_id": playlist_id,
        "search_query": search_query,
        "channel_handle": channel_handle,
        "is_shorts": is_shorts,
        "is_gaming_subdomain": is_gaming_sub,
        "is_music_subdomain": is_music_sub,
        "is_home_or_navigation": is_home_or_nav,
        "canonical_watch_url": canonical_url,
        "dynamic_block_key": dyn_key,
    }


def sanitize_youtube_display_url(raw_url: str) -> str:
    if not raw_url:
        return ""
    return scrub_prompt_pii(raw_url.strip())[:240]


_YOUTUBE_DISTRACTING_GENRES: frozenset[str] = frozenset(
    {
        "entertainment",
        "comedy",
        "gaming",
        "film & animation",
        "music",
        "sports",
    }
)

_YOUTUBE_EDUCATIONAL_GENRES: frozenset[str] = frozenset(
    {
        "education",
        "science & technology",
    }
)

_YT_GENRE_META_RE = re.compile(r'itemprop="genre"\s+content="([^"]+)"', re.IGNORECASE)
_YT_CATEGORY_JSON_RE = re.compile(r'"category"\s*:\s*"([^"]+)"')
_YT_KEYWORDS_META_RE = re.compile(r'<meta\s+name="keywords"\s+content="([^"]+)"', re.IGNORECASE)


def fetch_youtube_oembed_metadata(
    url_or_video_id: str,
    timeout_sec: float = 1.8,
    http_get: Any | None = None,
) -> dict[str, str]:
    """
    Resolve real YouTube `{title, author_name, author_url, genre, keywords}` directly from a YouTube
    link or `video_id` via YouTube's public oEmbed + watch-page metadata, cached per `video_id` in RAM.
    """
    raw = (url_or_video_id or "").strip()
    if not raw:
        return {}

    if _YOUTUBE_VIDEO_ID_RE.match(raw):
        vid = raw
        watch_url = f"https://www.youtube.com/watch?v={vid}"
    else:
        info = parse_youtube_link(url=raw)
        if not info["is_youtube"]:
            return {}
        vid = info["video_id"]
        watch_url = info["canonical_watch_url"] or raw

    cache_key = vid or watch_url
    with _YOUTUBE_OEMBED_LOCK:
        cached = _YOUTUBE_OEMBED_CACHE.get(cache_key)
        if cached is not None:
            return dict(cached)

    getter = http_get or requests.get
    oembed_endpoint = f"https://www.youtube.com/oembed?url={urlencode({'u': watch_url})[2:]}&format=json"
    result: dict[str, str] = {}
    try:
        resp = getter(oembed_endpoint, timeout=timeout_sec)
        if getattr(resp, "status_code", 0) == 200:
            payload = resp.json()
            if isinstance(payload, dict):
                result = {
                    "video_id": vid,
                    "title": str(payload.get("title") or "").strip()[:240],
                    "author_name": str(payload.get("author_name") or "").strip()[:120],
                    "author_url": str(payload.get("author_url") or "").strip()[:200],
                    "genre": str(payload.get("genre") or "").strip()[:60],
                    "keywords": str(payload.get("keywords") or "").strip()[:240],
                }
    except Exception:  # noqa: BLE001
        return {}

    # Enrich with YouTube's official watch-page `itemprop="genre"` and `<meta name="keywords">` when using live HTTP
    if http_get is None and vid and not result.get("genre"):
        try:
            page_resp = requests.get(
                watch_url,
                headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
                timeout=timeout_sec,
            )
            if page_resp.status_code == 200:
                html_head = page_resp.text[:350_000]
                m_genre = _YT_GENRE_META_RE.search(html_head) or _YT_CATEGORY_JSON_RE.search(html_head)
                m_kw = _YT_KEYWORDS_META_RE.search(html_head)
                if m_genre:
                    result["genre"] = m_genre.group(1).replace("\\u0026", "&").replace("&amp;", "&").strip()[:60]
                if m_kw:
                    result["keywords"] = m_kw.group(1).strip()[:240]
        except Exception:  # noqa: BLE001
            pass

    with _YOUTUBE_OEMBED_LOCK:
        if len(_YOUTUBE_OEMBED_CACHE) >= _MAX_YOUTUBE_OEMBED_CACHE:
            _YOUTUBE_OEMBED_CACHE.pop(next(iter(_YOUTUBE_OEMBED_CACHE)), None)
        _YOUTUBE_OEMBED_CACHE[cache_key] = dict(result)
    return dict(result)


def classify_rescuetime_activity(
    app_name: str = "",
    domain: str = "",
    title: str = "",
    app_category: str = "",
    custom_overrides: dict[str, dict[str, Any]] | None = None,
    url: str = "",
) -> dict[str, Any]:
    """
    Map `(app_name, domain, title, app_category, url)` onto RescueTime's 5-level scale (`-2`..`+2`)
    and 8 semantic categories in <0.1ms across macOS and Windows.
    """
    app_l = _ZERO_WIDTH_RE.sub("", (app_name or "")).strip().lower()
    dom_l = _ZERO_WIDTH_RE.sub("", (domain or "")).strip().lower()
    tit_l = _ZERO_WIDTH_RE.sub("", (title or "")).strip().lower()
    cat_l = _ZERO_WIDTH_RE.sub("", (app_category or "")).strip().lower()
    url_l = _ZERO_WIDTH_RE.sub("", (url or "")).strip().lower()
    app_base = app_l.rsplit("\\", 1)[-1].rsplit("/", 1)[-1].strip()
    app_stem = app_base[:-4] if app_base.endswith(".exe") else app_base
    is_browser = _is_browser_app(app_l)
    combined = f"{app_l} {dom_l} {tit_l}".strip()
    combined_with_url = f"{combined} {url_l}".strip()

    if not combined_with_url and not cat_l:
        return _pack_classification("Neutral", 0, 0.60)

    yt_info = parse_youtube_link(url=url, domain=dom_l, title=title)

    # 1. User custom rules override everything (for YouTube, require specific video/channel/keyword rather than bare youtube.com)
    if custom_overrides:
        for pattern, spec in custom_overrides.items():
            pat_l = pattern.strip().lower()
            if not pat_l:
                continue
            if yt_info["is_youtube"] and pat_l in YOUTUBE_MIXED_DOMAINS:
                continue
            if pat_l in combined_with_url or (yt_info["video_id"] and yt_info["video_id"].lower() == pat_l):
                lvl = int(spec.get("productivity_level", 0))
                cat = str(spec.get("category") or ("Productivity" if lvl > 0 else "Other"))
                return _pack_classification(cat, lvl, 1.0, source="user_override")

    is_ide_or_dev = not is_browser and (
        app_base in _PLUS_2_EXACT_APPS
        or app_stem in _PLUS_2_EXACT_APPS
        or any(ide in app_l for ide in _PLUS_2_APPS)
        or "developer" in cat_l
    )
    is_plus_2_domain = bool(dom_l) and any(d in dom_l for d in _PLUS_2_DOMAINS)

    # 2. LifeAnalytics dashboard / shield / native tray app -> +1 Productive
    if any(
        k in combined_with_url
        for k in (
            "deep-work-time.streamlit.app",
            "focustime_blocked",
            "localhost:8501",
            "127.0.0.1:8501",
            "localhost:8000",
            "127.0.0.1:8000",
        )
    ) or app_stem == "lifeanalytics" or (
        "lifeanalytics" in combined and not is_ide_or_dev and not is_plus_2_domain
    ):
        return _pack_classification("Productivity", 1, 0.96)

    # 2.5 Native macOS LSApplicationCategoryType & Windows `windows.category.games` / game launchers
    if ("game" in cat_l or "entertainment" in cat_l) and not is_browser:
        return _pack_classification("Entertainment", -2, 0.97)
    if not is_browser and (app_base in _MINUS_2_GAME_APPS or app_stem in _MINUS_2_GAME_APPS):
        return _pack_classification("Entertainment", -2, 0.97)

    # 3. Exact IDE / Terminal / Windows Developer Tool match -> +2 Very Productive
    if is_ide_or_dev:
        return _pack_classification("Coding", 2, 0.96)

    # 4. Smart Per-Link YouTube Evaluation (Shorts / Gaming vs. Study / Coding / Neutral Navigation)
    if yt_info["is_youtube"]:
        if yt_info["is_shorts"]:
            return _pack_classification(
                "Entertainment",
                -2,
                0.97,
                reason="YouTube Shorts (video ngắn giải trí gây đứt mạch tập trung).",
            )
        if yt_info["is_gaming_subdomain"]:
            return _pack_classification(
                "Entertainment",
                -2,
                0.96,
                reason="Trang chuyên game gaming.youtube.com.",
            )

        yt_clean_title = _strip_youtube_title_chrome(title).lower()
        yt_context = " ".join(
            part
            for part in (
                yt_clean_title,
                yt_info["search_query"].lower(),
                yt_info["channel_handle"].lower(),
            )
            if part
        ).strip()

        if yt_info["is_home_or_navigation"] and not yt_context:
            return _pack_classification(
                "Neutral",
                0,
                0.90,
                reason="Trang điều hướng YouTube (cho phép mở và tìm bài học).",
            )

        gamedev_sig = _match_youtube_signal(yt_context, _YOUTUBE_GAMEDEV_SIGNALS)
        if gamedev_sig:
            return _pack_classification(
                "Coding",
                2,
                0.91,
                reason=f"Nội dung học lập trình / phát triển kỹ thuật ({gamedev_sig}).",
            )

        gaming_sig = _match_youtube_signal(yt_context, _YOUTUBE_GAMING_ENTERTAINMENT_SIGNALS)
        coding_sig = _match_youtube_signal(yt_context, _YOUTUBE_STUDY_CODING_SIGNALS)
        edu_sig = _match_youtube_signal(yt_context, _YOUTUBE_STUDY_EDUCATION_SIGNALS)
        ambience_sig = _match_youtube_signal(yt_context, _YOUTUBE_STUDY_AMBIENCE_SIGNALS)

        if gaming_sig and (coding_sig or edu_sig):
            # Mixed academic + game signal -> low confidence so OpenAI resolves full context
            return _pack_classification(
                "Education" if edu_sig else "Coding",
                1,
                0.55,
                reason=f"Ngữ cảnh pha trộn ({coding_sig or edu_sig} vs {gaming_sig}), cần AI phân tích sâu.",
            )

        if gaming_sig:
            return _pack_classification(
                "Entertainment",
                -2,
                0.92,
                reason=f"Phát hiện video chơi game / giải trí trên YouTube ({gaming_sig}).",
            )

        if coding_sig:
            return _pack_classification(
                "Coding",
                2,
                0.92,
                reason=f"Video học lập trình / công nghệ trên YouTube ({coding_sig}).",
            )

        if edu_sig:
            return _pack_classification(
                "Education",
                2,
                0.92,
                reason=f"Video bài giảng / học tập trên YouTube ({edu_sig}).",
            )

        if ambience_sig:
            return _pack_classification(
                "Productivity",
                1,
                0.88,
                reason=f"Không gian đồng hành học tập / tập trung ({ambience_sig}).",
            )

        if yt_info["is_home_or_navigation"]:
            return _pack_classification(
                "Neutral",
                0,
                0.90,
                reason="Trang chủ / điều hướng YouTube.",
            )

        # Ambiguous YouTube link/video -> confidence 0.55 (<0.80) triggers OpenAI + oEmbed classification,
        # while staying non-blocking (0 Neutral) if offline so legitimate study videos are never falsely banned.
        return _pack_classification(
            "Neutral",
            0,
            0.55,
            reason="Đang chờ AI phân tích chi tiết đường link và tiêu đề video YouTube.",
        )

    is_safe_or_productive_domain = bool(dom_l) and (
        any(dom_l == sd or dom_l.endswith(f".{sd}") for sd in _SAFE_SEARCH_DOMAINS)
        or dom_l == "deep-work-time.streamlit.app"
        or dom_l.endswith(".deep-work-time.streamlit.app")
        or any(d in dom_l for d in _PLUS_2_DOMAINS)
    )
    app_and_dom = (dom_l if is_browser else f"{app_l} {dom_l}").strip()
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

    # 6. +1 Productive Workspace / Office / Enterprise Collaboration
    if (not is_browser and (app_base in _PLUS_1_EXACT_APPS or app_stem in _PLUS_1_EXACT_APPS)) or any(
        m in combined for m in _PLUS_1_MARKERS
    ):
        return _pack_classification("Productivity", 1, 0.88)

    if any(ai in combined for ai in ("chatgpt.com", "openai.com", "claude.ai", "gemini.google")):
        return _pack_classification("Productivity", 1, 0.82)

    # 7. -1 Distracting Shopping / News / Casual Chat
    if any(m in combined for m in _MINUS_1_MARKERS):
        cat = (
            "Social Media"
            if any(c in combined for c in ("zalo", "telegram", "messenger", "discord", "whatsapp"))
            else "Personal"
        )
        return _pack_classification(cat, -1, 0.86)

    # 7.5 OS category fallback (`windows.category.productivity` / `windows.category.communication`)
    if not is_browser and ("productivity" in cat_l or "communication" in cat_l):
        return _pack_classification("Productivity", 1, 0.85)

    # 8. 0 Neutral OS utilities (Finder / Explorer / Settings / Task Manager) or Browser blank/new-tab context
    if not is_browser and any(na in app_l for na in _NEUTRAL_APPS):
        return _pack_classification("Neutral", 0, 0.90)

    if is_browser and (not dom_l or dom_l in ("newtab", "extensions", "blank", "about:blank", "about:newtab")) and (
        not tit_l
        or tit_l in _BLANK_BROWSER_TITLES
        or tit_l.startswith("new tab - ")
        or tit_l.startswith("tab mới - ")
    ):
        return _pack_classification("Neutral", 0, 0.85)

    return _pack_classification("Other", 0, 0.45)


def _resolve_activity_os_label(current_activity: dict[str, Any]) -> str:
    """Resolve human-readable OS label (`Windows`, `macOS`, `Linux`) from activity telemetry."""
    raw_os = str(current_activity.get("os_platform") or "").strip().lower()
    raw_src = str(current_activity.get("source") or "").strip().lower()
    raw_app = str(current_activity.get("app_name") or "").strip().lower()
    if raw_os.startswith("win") or raw_src == "windows_native_app" or raw_app.endswith(".exe"):
        return "Windows"
    if raw_os in {"macos", "darwin", "mac", "osx"} or raw_src == "macos_native_app":
        return "macOS"
    if raw_os.startswith("linux"):
        return "Linux"
    return "Windows" if os.name == "nt" else "macOS"


def classify_activity_rule_based(title: str, notes: str = "") -> dict[str, Any]:
    """Backward-compatible rule classifier returning category + 5-level RescueTime rating."""
    return classify_rescuetime_activity(app_name="", domain="", title=f"{title} {notes}".strip())


_AI_KEY_NAMES = ("OPENROUTER_API_KEY", "OPENAI_API_KEY")


def resolve_default_ai_key() -> str:
    """Resolve the OpenRouter (preferred) or OpenAI key from env or local git-ignored `.env` / `secrets.toml`."""
    for name in _AI_KEY_NAMES:
        env_val = os.getenv(name, "").strip()
        if env_val:
            return env_val

    repo_root = Path(__file__).resolve().parents[1]
    dotenv_path = repo_root / ".env"
    if dotenv_path.is_file():
        try:
            lines = [ln.strip() for ln in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines()]
            for name in _AI_KEY_NAMES:
                for line in lines:
                    if line.startswith(f"{name}="):
                        val = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if val:
                            return val
        except OSError:
            pass

    secrets_path = repo_root / ".streamlit" / "secrets.toml"
    if secrets_path.is_file():
        try:
            parsed = tomllib.loads(secrets_path.read_text(encoding="utf-8", errors="ignore"))
            for name in _AI_KEY_NAMES:
                val = str(parsed.get(name, "")).strip()
                if val:
                    return val
        except Exception:
            pass
    return ""


class OpenAIStudyCoach:
    """
    Production OpenAI Smart Context Classifier & RescueTime Coach (`gpt-4o-mini`).
    Reads the OpenRouter / OpenAI key from constructor argument or environment — never hardcoded.
    Keys starting with `sk-or-` are sent to OpenRouter, every other key to OpenAI.
    """

    OPENAI_ENDPOINT = "https://api.openai.com/v1/chat/completions"
    OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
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
            api_key.strip() if api_key is not None else resolve_default_ai_key()
        )
        self.api_key = resolved_key
        self.model = (model or os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip()
        self.endpoint = self.OPENAI_ENDPOINT
        if resolved_key.startswith("sk-or-"):
            self.endpoint = self.OPENROUTER_ENDPOINT
            if "/" not in self.model:
                self.model = f"openai/{self.model}"  # OpenRouter ids are `vendor/model`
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
        url: str = "",
        allow_oembed: bool | None = None,
    ) -> dict[str, Any]:
        """Classify using <0.1ms RescueTime rules first; enrich YouTube links via oEmbed + OpenAI once (cached)."""
        self.last_used_remote_call = False
        combined_title = f"{title} {notes}".strip()
        yt_info = parse_youtube_link(url=url, domain=domain, title=combined_title)

        rule_res = classify_rescuetime_activity(
            app_name=app_name,
            domain=domain,
            title=combined_title,
            app_category=app_category,
            custom_overrides=custom_overrides,
            url=url,
        )

        oembed_meta: dict[str, str] = {}
        should_try_oembed = (
            allow_oembed
            if allow_oembed is not None
            else bool(allow_remote and "pytest" not in sys.modules)
        )
        if (
            yt_info["is_youtube"]
            and yt_info["video_id"]
            and rule_res.get("source") != "user_override"
            and (rule_res["confidence"] < 0.80 or _strip_youtube_title_chrome(combined_title).lower() in {"", "youtube"})
            and should_try_oembed
        ):
            oembed_meta = fetch_youtube_oembed_metadata(yt_info["video_id"])
            if oembed_meta.get("title") or oembed_meta.get("author_name") or oembed_meta.get("keywords"):
                enriched_title = " | ".join(
                    p
                    for p in (
                        oembed_meta.get("title", ""),
                        oembed_meta.get("author_name", ""),
                        oembed_meta.get("keywords", ""),
                        combined_title,
                    )
                    if p
                )
                enriched_rule = classify_rescuetime_activity(
                    app_name=app_name,
                    domain=domain or yt_info["host"],
                    title=enriched_title,
                    app_category=app_category,
                    custom_overrides=custom_overrides,
                    url=url,
                )
                # If still ambiguous and OpenAI is unavailable/offline, use YouTube's official genre tag
                yt_genre_low = (oembed_meta.get("genre") or "").strip().lower()
                if enriched_rule["confidence"] < 0.80 and not (self.is_configured and allow_remote):
                    if yt_genre_low in _YOUTUBE_DISTRACTING_GENRES:
                        enriched_rule = _pack_classification(
                            "Entertainment",
                            -2,
                            0.89,
                            reason=f"Danh mục gốc của video trên YouTube là giải trí ({oembed_meta.get('genre')}).",
                        )
                    elif yt_genre_low in _YOUTUBE_EDUCATIONAL_GENRES:
                        enriched_rule = _pack_classification(
                            "Education",
                            2,
                            0.89,
                            reason=f"Danh mục gốc của video trên YouTube là giáo dục/khoa học ({oembed_meta.get('genre')}).",
                        )
                enriched_rule["video_title"] = oembed_meta.get("title", "")
                enriched_rule["channel_name"] = oembed_meta.get("author_name", "")
                if oembed_meta.get("genre"):
                    enriched_rule["youtube_genre"] = oembed_meta["genre"]
                rule_res = enriched_rule

        if rule_res["confidence"] >= 0.80:
            return rule_res

        effective_title = oembed_meta.get("title") or _strip_youtube_title_chrome(combined_title) or combined_title
        channel_name = oembed_meta.get("author_name", "")
        yt_genre = oembed_meta.get("genre", "")
        yt_keywords = oembed_meta.get("keywords", "")
        safe_url = sanitize_youtube_display_url(yt_info["canonical_watch_url"] or url)
        safe_ctx = scrub_prompt_pii(
            f"App={app_name} | Domain={domain or yt_info['host']} | URL={safe_url} | "
            f"YouTubeGenre={yt_genre} | Channel={channel_name} | Title={effective_title} | Keywords={yt_keywords}"
        )[:520]
        cache_seed = (
            f"yt_vid:{yt_info['video_id']}"
            if (yt_info["is_youtube"] and yt_info["video_id"])
            else safe_ctx
        )
        ckey = self._cache_key("rt_classify_v5", cache_seed)
        # A website is judged once as a whole, so browsing many pages of it costs a single AI call.
        site = "" if yt_info["is_youtube"] else domain.strip().lower().removeprefix("www.")
        site_key = self._cache_key("rt_site_v1", site) if site else ""
        cached = (self._cache_get(site_key) if site_key else None) or self._cache_get(ckey)
        if cached is not None:
            return cached
        if not self.is_configured or not allow_remote:
            return rule_res

        if yt_info["is_youtube"]:
            prompt = (
                "Bạn là hệ thống AI phân loại đường link video YouTube cho chế độ tập trung học tập (Hyper Focus).\n"
                "Hãy xác định video/trang YouTube dưới đây là VIDEO HỌC TẬP / LẬP TRÌNH / KIẾN THỨC hay CHƠI GAME / GIẢI TRÍ:\n"
                "- Chọn productivity_level = +2 và category = 'Coding' hoặc 'Education' nếu là bài giảng, hướng dẫn lập trình, "
                "toán/lý/hóa/sinh/kinh tế, học ngoại ngữ (IELTS/TOEIC/JLPT...), giải đề, khoa học, kỹ năng chuyên môn.\n"
                "- Chọn productivity_level = +1 và category = 'Productivity' nếu là Study With Me, Pomodoro, phương pháp học tập, tin công nghệ chuyên sâu.\n"
                "- Chọn productivity_level = 0 và category = 'Neutral' nếu chỉ là trang chủ/tìm kiếm chung chưa mở video giải trí.\n"
                "- Chọn productivity_level = -2 và category = 'Entertainment' nếu là chơi game (gameplay, stream game, highlight esports), "
                "YouTube Shorts, MV âm nhạc giải trí, phim ảnh/review phim, hài/prank/troll, mukbang, drama/showbiz.\n"
                'Trả về đúng JSON: {"category": "...", "productivity_level": 2, "confidence": 0.92, "reason": "1 câu tiếng Việt giải thích ngắn gọn"}\n'
                f"Thông tin link YouTube: {safe_ctx}"
            )
        else:
            site_rule = (
                f"- Đánh giá CẢ WEBSITE {site}, không chỉ trang đang mở. Chọn category = 'Entertainment' và "
                "productivity_level = -2 nếu mục đích chính của website là giải trí: xem phim/anime, nghe nhạc, chơi game, "
                "truyện tranh/tiểu thuyết, video ngắn, ảnh chế, showbiz, cá cược, thể thao.\n"
                "- Website có cả nội dung học tập/công việc lẫn giải trí (báo chí, hỏi đáp, blog, kho tài liệu), "
                "hoặc không đủ thông tin để biết: KHÔNG chọn 'Entertainment', để productivity_level = 0.\n"
                if site
                else ""
            )
            prompt = (
                "Phân loại hoạt động máy tính/trình duyệt theo thang RescueTime:\n"
                f"{site_rule}"
                f"- category thuộc: {', '.join(VALID_CATEGORIES)}\n"
                "- productivity_level thuộc [-2, -1, 0, 1, 2] (+2 Rất hiệu quả, +1 Hiệu quả, 0 Trung tính, -1 Xao nhãng, -2 Rất xao nhãng).\n"
                'Trả về JSON: {"category": "...", "productivity_level": 0, "confidence": 0.85, "reason": "Giải thích ngắn gọn"}\n'
                f"Ngữ cảnh: {safe_ctx}"
            )
        try:
            self.last_used_remote_call = True
            resp = requests.post(
                self.endpoint,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are a precise RescueTime & YouTube educational-vs-gaming JSON classifier.",
                        },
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
            reason_txt = str(parsed.get("reason") or "").strip()[:220]
            result = _pack_classification(
                category=cat,
                level=lvl,
                confidence=float(parsed.get("confidence", 0.88)),
                source=f"openai:{self.model}",
                reason=reason_txt,
            )
            if oembed_meta.get("title"):
                result["video_title"] = oembed_meta["title"]
            if oembed_meta.get("author_name"):
                result["channel_name"] = oembed_meta["author_name"]
            # An unsure verdict (e.g. the title was still loading) only sticks to this page, not the whole site.
            self._cache_set(site_key if site_key and result["confidence"] >= 0.80 else ckey, result)
            return dict(result)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return rule_res

    def classify_youtube_url(
        self,
        url: str,
        window_title: str = "",
        custom_overrides: dict[str, dict[str, Any]] | None = None,
        allow_remote: bool = True,
        allow_oembed: bool = True,
        prefer_ai: bool = True,
    ) -> dict[str, Any]:
        """
        Inspect a YouTube link end-to-end (URL structure + YouTube oEmbed metadata + Rules + OpenAI AI)
        and return a detailed FocusTime allow/block verdict with Vietnamese reasoning.
        """
        self.last_used_remote_call = False
        yt_info = parse_youtube_link(url=url, title=window_title)
        if not yt_info["is_youtube"]:
            base = self.classify_activity(
                title=window_title or url,
                domain=(urlparse(url).hostname or "").lower().lstrip("www."),
                custom_overrides=custom_overrides,
                allow_remote=allow_remote,
                url=url,
                allow_oembed=False,
            )
            lvl = int(base["productivity_level"])
            should_blk = lvl <= -2
            return {
                **base,
                "is_youtube": False,
                "video_id": "",
                "canonical_url": sanitize_youtube_display_url(url),
                "video_title": window_title,
                "channel_name": "",
                "should_block_in_focustime": should_blk,
                "verdict": "block_distraction" if should_blk else ("allow_study" if lvl > 0 else "allow_neutral"),
                "reason": base.get("reason") or ("Trang gây xao nhãng (-2)." if should_blk else "Trang được phép truy cập."),
            }

        oembed_meta: dict[str, str] = {}
        if yt_info["video_id"] and allow_oembed:
            oembed_meta = fetch_youtube_oembed_metadata(yt_info["video_id"])

        video_title = oembed_meta.get("title") or _strip_youtube_title_chrome(window_title)
        channel_name = oembed_meta.get("author_name", "")
        yt_genre = oembed_meta.get("genre", "")
        yt_keywords = oembed_meta.get("keywords", "")
        combined_title = " | ".join(p for p in (video_title, channel_name, yt_keywords) if p) or window_title or "YouTube"

        rule_res = classify_rescuetime_activity(
            app_name="Browser",
            domain=yt_info["host"],
            title=combined_title,
            custom_overrides=custom_overrides,
            url=url,
        )
        if rule_res["confidence"] < 0.80 and yt_genre:
            gl = yt_genre.lower()
            if gl in _YOUTUBE_DISTRACTING_GENRES:
                rule_res = _pack_classification(
                    "Entertainment",
                    -2,
                    0.78,
                    reason=f"Danh mục YouTube gốc là giải trí ({yt_genre}).",
                )
            elif gl in _YOUTUBE_EDUCATIONAL_GENRES:
                rule_res = _pack_classification(
                    "Education",
                    2,
                    0.78,
                    reason=f"Danh mục YouTube gốc là giáo dục/khoa học ({yt_genre}).",
                )

        final_res = dict(rule_res)
        # Invoke OpenAI when ambiguous OR when prefer_ai=True on a real video (excluding deterministic user_override / Shorts)
        need_ai = (
            self.is_configured
            and allow_remote
            and rule_res.get("source") != "user_override"
            and not yt_info["is_shorts"]
            and not yt_info["is_gaming_subdomain"]
            and not yt_info["is_home_or_navigation"]
            and (rule_res["confidence"] < 0.80 or (prefer_ai and bool(yt_info["video_id"] or video_title)))
        )

        if need_ai:
            safe_url = sanitize_youtube_display_url(yt_info["canonical_watch_url"] or url)
            safe_ctx = scrub_prompt_pii(
                f"URL={safe_url} | YouTubeGenre={yt_genre} | Channel={channel_name} | "
                f"Title={video_title or window_title} | Keywords={yt_keywords} | SearchQuery={yt_info['search_query']}"
            )[:520]
            cache_seed = f"yt_direct:{yt_info['video_id']}" if yt_info["video_id"] else f"yt_direct:{safe_ctx}"
            ckey = self._cache_key("rt_yt_url_v1", cache_seed)
            cached = self._cache_get(ckey)
            if cached is not None:
                final_res = dict(cached)
            else:
                prompt = (
                    "Bạn là AI kiểm duyệt đường link YouTube cho chế độ tập trung học tập (Hyper Focus).\n"
                    "Phân tích thông tin video YouTube bên dưới để quyết định CHO PHÉP HỌC hay CHẶN (GAME / GIẢI TRÍ):\n"
                    "- productivity_level = +2, category = 'Coding' hoặc 'Education': Video học tập, bài giảng, lập trình, "
                    "toán/khoa học/kinh tế, ngoại ngữ (IELTS/TOEIC/JLPT...), giải đề, tài liệu nghiên cứu.\n"
                    "- productivity_level = +1, category = 'Productivity': Study With Me, Pomodoro, kỹ năng làm việc, công nghệ.\n"
                    "- productivity_level = 0, category = 'Neutral': Trang chủ/tìm kiếm/tra cứu trung tính.\n"
                    "- productivity_level = -2, category = 'Entertainment': Chơi game (gameplay, stream game, highlight esports), "
                    "Shorts, MV ca nhạc giải trí, phim/review phim, hài/prank/troll, mukbang, showbiz/drama.\n"
                    'Trả về JSON: {"category": "...", "productivity_level": 2, "confidence": 0.94, "reason": "1 câu tiếng Việt giải thích rõ vì sao cho phép học hoặc chặn"}\n'
                    f"Dữ liệu link YouTube: {safe_ctx}"
                )
                try:
                    self.last_used_remote_call = True
                    resp = requests.post(
                        self.endpoint,
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": self.model,
                            "temperature": 0.1,
                            "response_format": {"type": "json_object"},
                            "messages": [
                                {
                                    "role": "system",
                                    "content": "You are a precise YouTube educational-vs-gaming link classifier returning JSON.",
                                },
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
                    final_res = _pack_classification(
                        category=cat,
                        level=lvl,
                        confidence=float(parsed.get("confidence", 0.92)),
                        source=f"openai:{self.model}",
                        reason=str(parsed.get("reason") or "").strip()[:240],
                    )
                    self._cache_set(ckey, final_res)
                except (requests.RequestException, ValueError, KeyError, TypeError):
                    final_res = dict(rule_res)

        lvl = int(final_res["productivity_level"])
        should_blk = bool(yt_info["is_shorts"] or yt_info["is_gaming_subdomain"] or lvl <= -2)
        verdict = (
            "block_distraction"
            if should_blk
            else ("allow_study" if lvl > 0 else "allow_neutral")
        )
        return {
            **final_res,
            "is_youtube": True,
            "video_id": yt_info["video_id"],
            "canonical_url": yt_info["canonical_watch_url"] or sanitize_youtube_display_url(url),
            "dynamic_block_key": yt_info["dynamic_block_key"] if should_blk else "",
            "video_title": video_title,
            "channel_name": channel_name,
            "should_block_in_focustime": should_blk,
            "verdict": verdict,
            "reason": final_res.get("reason")
            or (
                "Video chơi game / giải trí — sẽ bị chặn khi bật Hyper Focus."
                if should_blk
                else "Video học tập / làm việc — được phép mở khi bật Hyper Focus."
            ),
        }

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
                self.endpoint,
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
        Produce a proactive real-time Vietnamese AI suggestion for Tab 1 & the macOS/Windows Tray
        tailored to the exact foreground app/tab currently open.
        """
        ft = focustime or {}
        ft_active = bool(ft.get("is_active", False))

        os_label = _resolve_activity_os_label(current_activity)
        safe_app = scrub_prompt_pii(str(current_activity.get("app_name") or os_label))[:60]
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
            "os_label": os_label,
            "provider": "rule_fallback",
            "updated_at": now_iso,
        }

        self.last_used_remote_call = False
        if not self.is_configured:
            return fallback_obj

        bucket_90s = int(streak_sec // 90)
        ctx_payload = json.dumps(
            {
                "os": os_label,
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
            f"Bạn là AI Coach thời gian thực của ứng dụng {os_label} LifeAnalytics (kiểu RescueTime AI). "
            "Dựa trên ứng dụng/tab người dùng ĐANG MỞ ngay lúc này và chỉ số hôm nay, hãy trả về JSON: "
            '{"headline": "1 câu tiêu đề tiếng Việt ngắn gọn nhắc đúng tên app/web đang mở", '
            '"suggestion": "2 câu gợi ý hành động cực kỳ cụ thể cho 15-25 phút tới bằng tiếng Việt", '
            '"recommended_action": "start_focustime hoặc keep_going hoặc take_break"}. '
            "Tuyệt đối không bịa số liệu ngoài JSON đầu vào."
        )
        try:
            self.last_used_remote_call = True
            resp = requests.post(
                self.endpoint,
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
                "os_label": os_label,
                "provider": f"openai:{self.model}",
                "updated_at": now_iso,
            }
            self._cache_set(ckey, out)
            return dict(out)
        except (requests.RequestException, ValueError, KeyError, TypeError):
            return fallback_obj
