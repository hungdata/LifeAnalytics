"""Unit tests for RescueTime 5-Level Taxonomy, Productivity Pulse, Focus Score & OpenAI Coach."""

from __future__ import annotations

from ml_engine.analytics.web_stats import build_7x24_study_heatmap, compute_peak_focus_window
from ml_engine.insights.insight_generator import generate_non_causal_insights
from ml_engine.openai_service import (
    WINDOWS_BROWSER_EXES,
    OpenAIStudyCoach,
    classify_activity_rule_based,
    classify_rescuetime_activity,
    scrub_prompt_pii,
)
from ml_engine.scoring.focus_score import calculate_focus_score, calculate_productivity_pulse


def test_rescuetime_5_level_classification_and_custom_overrides() -> None:
    ide = classify_rescuetime_activity(app_name="Visual Studio Code", title="main.py")
    assert ide["productivity_level"] == 2
    assert ide["category"] == "Coding"

    yt_lecture = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="youtube.com",
        title="MIT Linear Algebra Lecture 1",
    )
    assert yt_lecture["productivity_level"] == 2
    assert yt_lecture["category"] == "Education"

    la_dash = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="localhost:8501",
        title="LifeAnalytics Dashboard",
    )
    assert la_dash["productivity_level"] == 1

    blank_chrome = classify_rescuetime_activity(app_name="Google Chrome", domain="", title="New Tab")
    assert blank_chrome["productivity_level"] == 0

    zalo = classify_rescuetime_activity(app_name="Zalo", title="Chat")
    assert zalo["productivity_level"] == -1

    tiktok = classify_rescuetime_activity(domain="tiktok.com", title="For You")
    assert tiktok["productivity_level"] == -2

    chess_native = classify_rescuetime_activity(
        app_name="Chess",
        title="Game 1",
        app_category="public.app-category.board-games",
    )
    assert chess_native["productivity_level"] == -2
    assert chess_native["category"] == "Entertainment"

    chess_web = classify_rescuetime_activity(domain="chess.com", title="Play Chess Online")
    assert chess_web["productivity_level"] == -2

    overridden = classify_rescuetime_activity(
        domain="reddit.com",
        title="r/LocalLLaMA",
        custom_overrides={"reddit.com": {"productivity_level": 1, "category": "Education"}},
    )
    assert overridden["productivity_level"] == 1
    assert overridden["source"] == "user_override"

    legacy = classify_activity_rule_based("GitHub Pull Request: Optimize FastAPI SQL")
    assert legacy["productivity_level"] == 2


def test_productivity_pulse_math_and_5_level_breakdown() -> None:
    events = [
        {"duration_sec": 1800, "productivity_level": 2},   # 30m * 1.00 = 1800
        {"duration_sec": 600, "productivity_level": 1},    # 10m * 0.75 = 450
        {"duration_sec": 600, "productivity_level": -2},   # 10m * 0.00 = 0
    ]
    pulse = calculate_productivity_pulse(events)
    assert pulse["total_active_sec"] == 3000.0
    assert pulse["focus_work_sec"] == 2400.0
    assert pulse["distracting_sec"] == 600.0
    assert pulse["pulse_score"] == 75.0
    assert pulse["pulse_band"] == "Very Productive"


def test_prompt_pii_scrubber_and_focus_score_monotonicity() -> None:
    dirty = "Study https://example.com/auth?access_token=topsecret99&topic=ml user@school.edu.vn"
    clean = scrub_prompt_pii(dirty)
    assert "topsecret99" not in clean
    assert "user@school.edu.vn" not in clean

    high_focus = calculate_focus_score(5.0, 5.0, 50.0, 0.1, 1, 4, 4)
    low_focus = calculate_focus_score(5.0, 5.0, 15.0, 2.5, 25, 4, 4)
    assert high_focus.total_score > low_focus.total_score


def test_7x24_heatmap_and_offline_insight_fallback() -> None:
    unit_events = [
        {
            "start_ts": "2026-05-04T02:00:00Z",
            "duration_sec": 3000,
            "category": "Coding",
            "productivity_level": 2,
            "title": "unit_test_coding_block",
            "tab_switches": 2,
        }
    ]
    heatmap = build_7x24_study_heatmap(unit_events, tz_name="Asia/Ho_Chi_Minh")
    assert heatmap[0, 9] == 50.0
    assert compute_peak_focus_window(unit_events, tz_name="Asia/Ho_Chi_Minh") == "09:00 – 10:00"

    coach = OpenAIStudyCoach(api_key="")
    assert coach.is_configured is False
    ins = generate_non_causal_insights(
        metrics_summary={"study_hours": 0.83, "study_goal_hours": 4.0, "productivity_pulse": 85.0},
        focus_breakdown={"total_score": 78.0, "band_label": "Khá tốt"},
        sessions=unit_events,
        api_key="",
    )
    assert "Correlation" in ins["insight_markdown"]

    nudge_dist = coach.generate_live_nudge(
        current_activity={"app_name": "Google Chrome", "domain": "tiktok.com", "productivity_level": -2, "streak_sec": 30},
        today_summary={"productivity_pulse": 42.0, "focus_work_sec": 600, "distracting_sec": 900, "distraction_shifts_per_hour": 4.0},
        focustime={"is_active": False},
    )
    assert nudge_dist["recommended_action"] == "start_focustime"
    assert "tiktok.com" in nudge_dist["headline"]

    nudge_break = coach.generate_live_nudge(
        current_activity={"app_name": "Visual Studio Code", "domain": "", "productivity_level": 2, "streak_sec": 3300},
        today_summary={"productivity_pulse": 92.0, "focus_work_sec": 3300, "distracting_sec": 0},
        focustime={"is_active": True},
    )
    assert nudge_break["recommended_action"] == "take_break"


def test_classifier_safe_search_shield_and_plus2_false_positive_guards() -> None:
    # 1. Safe search domains with distractor search queries must NOT classify as -2
    for search_domain, title in (
        ("google.com", "facebook - Google Search"),
        ("www.google.com", "tiktok - Google Search"),
        ("google.com.vn", "instagram - Tìm trên Google"),
        ("duckduckgo.com", "facebook at DuckDuckGo"),
        ("bing.com", "reddit - Search"),
    ):
        res = classify_rescuetime_activity(
            app_name="Google Chrome",
            domain=search_domain,
            title=title,
        )
        assert res["productivity_level"] >= 0, f"Unexpected -2 for {search_domain}: {res}"

    # 2. deep-work-time.streamlit.app & focustime_blocked shield screen -> +1 Productivity
    shield = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="deep-work-time.streamlit.app",
        title="Đã giữ nhịp làm việc sâu trước facebook.com",
    )
    assert shield["productivity_level"] == 1
    assert shield["category"] == "Productivity"

    shield_param = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="",
        title="focustime_blocked=1&domain=facebook.com",
    )
    assert shield_param["productivity_level"] == 1
    assert shield_param["category"] == "Productivity"

    # 3. +2 productive domain with distractor repo/title stays +2 Coding
    gh_react = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="github.com",
        title="facebook/react",
    )
    assert gh_react["productivity_level"] == 2
    assert gh_react["category"] == "Coding"

    # 4. Real distractor domain and empty-domain distractor title remain -2
    fb_dom = classify_rescuetime_activity(domain="facebook.com", title="Home")
    assert fb_dom["productivity_level"] == -2
    assert fb_dom["category"] == "Social Media"

    fb_empty_dom = classify_rescuetime_activity(app_name="Google Chrome", domain="", title="Facebook")
    assert fb_empty_dom["productivity_level"] == -2
    assert fb_empty_dom["category"] == "Social Media"

    # 5. YouTube Shorts and generic YouTube remain -2
    yt_shorts = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="youtube.com",
        title="Funny clip #shorts",
    )
    assert yt_shorts["productivity_level"] == -2
    assert yt_shorts["category"] == "Entertainment"


def test_windows_ide_terminal_office_comm_game_and_category_taxonomy() -> None:
    # 1. Windows IDEs, Terminals & Developer tools -> +2 Coding
    for app_name, title, cat_hint in (
        ("devenv.exe", "LifeAnalytics.sln - Microsoft Visual Studio", ""),
        ("Microsoft Visual Studio", "Program.cs", ""),
        ("WindowsTerminal.exe", "Windows PowerShell", ""),
        ("pwsh.exe", "pwsh - git status", ""),
        ("powershell.exe", "Administrator: Windows PowerShell", ""),
        ("cmd.exe", "Command Prompt", ""),
        ("wsl.exe", "Ubuntu-24.04", ""),
        ("ssms.exe", "SQLQuery1.sql - SQL Server Management Studio", ""),
        ("Code.exe", "main.py - Visual Studio Code", ""),
        ("cursor.exe", "openai_service.py - Cursor", ""),
        ("windsurf.exe", "schema.sql - Windsurf", ""),
        ("custom_debugger.exe", "Trace Session", "windows.category.developer"),
    ):
        res = classify_rescuetime_activity(app_name=app_name, title=title, app_category=cat_hint)
        assert res["productivity_level"] == 2, f"Expected +2 for {app_name}: {res}"
        assert res["category"] == "Coding"
        assert res["confidence"] >= 0.90

    # 2. Windows Office, Enterprise Productivity & Teams -> +1 Productivity
    for app_name, title, cat_hint in (
        ("WINWORD.EXE", "Thesis_Draft.docx - Word", ""),
        ("EXCEL.EXE", "Budget_2026.xlsx - Excel", ""),
        ("POWERPNT.EXE", "Defense_Deck.pptx - PowerPoint", ""),
        ("ONENOTE.EXE", "Project Meeting Notes - OneNote", ""),
        ("OUTLOOK.EXE", "Inbox - Outlook", ""),
        ("olk.exe", "Calendar - Outlook", ""),
        ("ms-teams.exe", "Architecture Review | Microsoft Teams", ""),
        ("Teams.exe", "Daily Standup", "windows.category.communication"),
        ("InternalPlanner.exe", "Q4 Roadmap", "windows.category.productivity"),
    ):
        res = classify_rescuetime_activity(app_name=app_name, title=title, app_category=cat_hint)
        assert res["productivity_level"] == 1, f"Expected +1 for {app_name}: {res}"
        assert res["category"] == "Productivity"

    # 3. Windows File Explorer & OS utilities -> 0 Neutral
    for app_name, title in (
        ("explorer.exe", "This PC"),
        ("File Explorer", "Downloads"),
        ("Taskmgr.exe", "Task Manager"),
        ("SystemSettings.exe", "Settings"),
        ("LockApp.exe", "Windows Default Lock Screen"),
    ):
        res = classify_rescuetime_activity(app_name=app_name, title=title)
        assert res["productivity_level"] == 0, f"Expected 0 Neutral for {app_name}: {res}"
        assert res["category"] == "Neutral"

    # 4. Windows casual messengers (even with `windows.category.communication`) -> -1 Social Media
    for app_name in ("Zalo.exe", "Discord.exe", "Telegram.exe", "WhatsApp.exe"):
        res = classify_rescuetime_activity(
            app_name=app_name,
            title="Tin nhắn mới",
            app_category="windows.category.communication",
        )
        assert res["productivity_level"] == -1, f"Expected -1 for {app_name}: {res}"
        assert res["category"] == "Social Media"

    # 5. Windows Games & Launchers -> -2 Entertainment (without false-matching CS231n lectures!)
    for app_name, title, cat_hint in (
        ("steam.exe", "Steam", ""),
        ("epicgameslauncher.exe", "Epic Games", ""),
        ("RiotClientServices.exe", "Riot Client", ""),
        ("VALORANT-Win64-Shipping.exe", "VALORANT", ""),
        ("LeagueClientUx.exe", "League of Legends", ""),
        ("RobloxPlayerBeta.exe", "Roblox", ""),
        ("cs2.exe", "Counter-Strike 2", ""),
        ("GenshinImpact.exe", "Genshin Impact", ""),
        ("UnknownGame.exe", "Arena Match", "windows.category.games"),
    ):
        res = classify_rescuetime_activity(app_name=app_name, title=title, app_category=cat_hint)
        assert res["productivity_level"] == -2, f"Expected -2 for {app_name}: {res}"
        assert res["category"] == "Entertainment"

    cs231n = classify_rescuetime_activity(
        app_name="Code.exe",
        title="cs231n_deep_learning_assignment.py",
    )
    assert cs231n["productivity_level"] == 2
    assert cs231n["category"] == "Coding"


def test_all_24_windows_browsers_classification_and_zero_width_edge() -> None:
    assert len(WINDOWS_BROWSER_EXES) == 24
    for browser_exe in sorted(WINDOWS_BROWSER_EXES):
        blank = classify_rescuetime_activity(app_name=browser_exe, domain="", title="New Tab")
        assert blank["productivity_level"] == 0, f"Blank tab failed for {browser_exe}: {blank}"
        assert blank["category"] == "Neutral"

        coding = classify_rescuetime_activity(
            app_name=browser_exe,
            domain="github.com",
            title="hungdata/LifeAnalytics: Pull Request #12",
        )
        assert coding["productivity_level"] == 2, f"GitHub failed for {browser_exe}: {coding}"
        assert coding["category"] == "Coding"

        social = classify_rescuetime_activity(
            app_name=browser_exe,
            domain="facebook.com",
            title="Facebook",
        )
        assert social["productivity_level"] == -2, f"Facebook failed for {browser_exe}: {social}"
        assert social["category"] == "Social Media"

        safe_q = classify_rescuetime_activity(
            app_name=browser_exe,
            domain="google.com",
            title="tiktok - Google Search",
        )
        assert safe_q["productivity_level"] >= 0, f"Safe search failed for {browser_exe}: {safe_q}"

    # Microsoft Edge title/app with U+200B zero-width space
    edge_zwsp_blank = classify_rescuetime_activity(
        app_name="Microsoft\u200b Edge",
        domain="",
        title="New Tab - Microsoft\u200b Edge",
    )
    assert edge_zwsp_blank["productivity_level"] == 0

    edge_zwsp_code = classify_rescuetime_activity(
        app_name="Microsoft\u200b Edge",
        domain="leetcode.com",
        title="Two Sum - LeetCode - Microsoft\u200b Edge",
    )
    assert edge_zwsp_code["productivity_level"] == 2


def test_windows_prompt_pii_scrubber_and_live_nudge_windows_os_label(monkeypatch) -> None:
    import requests as req_mod

    dirty_win = (
        r"Compiling C:\Users\minh_tran\repos\core\auth.py and D:\Users\admin_pc\env.txt "
        r"and \\?\C:\Users\qa_lead\secret.pem with key sk-proj-1234567890abcdef"
    )
    scrubbed = scrub_prompt_pii(dirty_win)
    assert "minh_tran" not in scrubbed
    assert "admin_pc" not in scrubbed
    assert "qa_lead" not in scrubbed
    assert "1234567890abcdef" not in scrubbed
    assert "C:\\Users\\[REDACTED_USER]\\" in scrubbed
    assert "[REDACTED_API_KEY]" in scrubbed

    # Offline fallback uses "Windows" (never "macOS") for Windows sessions
    offline_coach = OpenAIStudyCoach(api_key="")
    win_nudge = offline_coach.generate_live_nudge(
        current_activity={
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "",
            "domain": "",
            "productivity_level": 0,
            "streak_sec": 10.0,
        },
        today_summary={"productivity_pulse": 62.0, "focus_work_sec": 1200},
        focustime={"is_active": False},
    )
    assert win_nudge["os_label"] == "Windows"
    assert "Windows" in win_nudge["headline"]
    assert "macOS" not in win_nudge["headline"]

    # Remote OpenAI prompt uses "ứng dụng Windows LifeAnalytics" for Windows sessions
    OpenAIStudyCoach._shared_cache.clear()
    captured_payloads: list[dict] = []

    class _FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"headline":"Đang code trên Code.exe","suggestion":"Giữ nhịp 25 phút.","recommended_action":"keep_going"}'
                        }
                    }
                ]
            }

    def _fake_post(_url, headers=None, json=None, timeout=None):  # noqa: A002, ARG001
        captured_payloads.append(json)
        return _FakeResp()

    monkeypatch.setattr(req_mod, "post", _fake_post)
    remote_coach = OpenAIStudyCoach(api_key="sk-test-windows-coach-key")
    remote_nudge = remote_coach.generate_live_nudge(
        current_activity={
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "Code.exe",
            "domain": "",
            "title": r"C:\Users\win_dev\app\main.py - Visual Studio Code",
            "productivity_level": 2,
            "streak_sec": 300.0,
        },
        today_summary={"productivity_pulse": 88.0, "focus_work_sec": 1800, "distracting_sec": 0},
        focustime={"is_active": True},
        force_refresh=True,
    )
    assert remote_nudge["os_label"] == "Windows"
    assert len(captured_payloads) == 1
    sys_msg = captured_payloads[0]["messages"][0]["content"]
    user_msg = captured_payloads[0]["messages"][1]["content"]
    assert "ứng dụng Windows LifeAnalytics" in sys_msg
    assert "macOS" not in sys_msg
    assert "win_dev" not in user_msg


def test_youtube_smart_link_parser_oembed_and_ai_classifier(monkeypatch) -> None:
    import requests as req_mod

    from ml_engine.openai_service import (
        _YOUTUBE_OEMBED_CACHE,
        fetch_youtube_oembed_metadata,
        parse_youtube_link,
    )

    # 1. URL parsing across watch?v=, youtu.be/, shorts/, search_query=, gaming.youtube.com, and Home
    p_watch = parse_youtube_link("https://www.youtube.com/watch?v=aircAruvnKk&list=PL123")
    assert p_watch["is_youtube"] is True
    assert p_watch["video_id"] == "aircAruvnKk"
    assert p_watch["playlist_id"] == "PL123"
    assert p_watch["is_shorts"] is False
    assert p_watch["dynamic_block_key"] == "yt:v:aircaruvnkk"

    p_short_url = parse_youtube_link("https://youtu.be/dQw4w9WgXcQ")
    assert p_short_url["video_id"] == "dQw4w9WgXcQ"

    p_shorts = parse_youtube_link("https://www.youtube.com/shorts/abcDEF12345")
    assert p_shorts["is_shorts"] is True
    assert p_shorts["video_id"] == "abcDEF12345"

    p_home = parse_youtube_link("https://www.youtube.com/", domain="youtube.com", title="YouTube")
    assert p_home["is_home_or_navigation"] is True

    # 2. YouTube Home & Study videos (Vietnamese + English + GameDev + Study With Me) are ALLOWED (>= 0)
    home_cls = classify_rescuetime_activity(
        app_name="Google Chrome",
        domain="youtube.com",
        title="YouTube",
        url="https://www.youtube.com/",
    )
    assert home_cls["productivity_level"] == 0

    for study_title, study_url, expected_min_lvl in (
        ("Bài giảng Giải tích 1 - Đạo hàm và Vi phân - YouTube", "https://www.youtube.com/watch?v=STUDY_MATH1", 2),
        ("IELTS Listening Practice Test 2026 - YouTube", "https://www.youtube.com/watch?v=STUDY_IELTS", 2),
        ("System Design Interview: Distributed Cache - YouTube", "https://www.youtube.com/watch?v=STUDY_SYS01", 2),
        ("Lập trình game 2D với Unity và C# cho người mới - YouTube", "https://www.youtube.com/watch?v=STUDY_UNITY", 2),
        ("2-Hour Study With Me Pomodoro Timer - YouTube", "https://www.youtube.com/watch?v=STUDY_POMO1", 1),
    ):
        res = classify_rescuetime_activity(
            app_name="Google Chrome",
            domain="youtube.com",
            title=study_title,
            url=study_url,
        )
        assert res["productivity_level"] >= expected_min_lvl, f"Study video wrongly penalized: {study_title} -> {res}"

    # 3. Gaming, Esports, Movies, MVs & Shorts on YouTube are BLOCKED (-2)
    for game_title, game_url in (
        ("Valorant Highlight Leo Rank Thách Đấu - YouTube", "https://www.youtube.com/watch?v=GAME_VAL001"),
        ("Trực tiếp MixiGaming Stream Tối Nay - YouTube", "https://www.youtube.com/watch?v=GAME_MIXI01"),
        ("Minecraft Survival Gameplay Ep 12 - YouTube", "https://www.youtube.com/watch?v=GAME_MC0012"),
        ("Sơn Tùng M-TP | Official MV - YouTube", "https://www.youtube.com/watch?v=ENT_MV00001"),
        ("Tóm tắt Review Phim Hài Hành Động Mới Nhất - YouTube", "https://www.youtube.com/watch?v=ENT_MOV0001"),
        ("Live Arena", "https://gaming.youtube.com/watch?v=GAME_SUB001"),
    ):
        res = classify_rescuetime_activity(
            app_name="Google Chrome",
            domain="youtube.com",
            title=game_title,
            url=game_url,
        )
        assert res["productivity_level"] == -2, f"Gaming/Ent video missed: {game_title} -> {res}"
        assert res["category"] == "Entertainment"

    # 4. Ambiguous YouTube video triggers oEmbed + OpenAI gpt-4o-mini ONCE and caches by video_id
    OpenAIStudyCoach._shared_cache.clear()
    _YOUTUBE_OEMBED_CACHE.clear()
    openai_calls: list[dict] = []

    class _FakeOEmbedResp:
        status_code = 200

        def json(self) -> dict:
            return {
                "title": "Sự sụp đổ của nền văn minh Maya cổ đại",
                "author_name": "Kênh Kiến Thức Khoa Học",
                "author_url": "https://www.youtube.com/@kienthuc",
            }

    class _FakeOpenAIResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"category":"Education","productivity_level":2,"confidence":0.93,"reason":"Tài liệu lịch sử học thuật"}'
                        }
                    }
                ]
            }

    monkeypatch.setattr(req_mod, "get", lambda _u, timeout=1.8: _FakeOEmbedResp())

    def _fake_ai_post(_url, headers=None, json=None, timeout=None):  # noqa: A002, ARG001
        openai_calls.append(json)
        return _FakeOpenAIResp()

    monkeypatch.setattr(req_mod, "post", _fake_ai_post)

    meta = fetch_youtube_oembed_metadata("https://www.youtube.com/watch?v=AMBIG_VID99")
    assert meta["author_name"] == "Kênh Kiến Thức Khoa Học"

    ai_coach = OpenAIStudyCoach(api_key="sk-test-yt-classifier-key")
    first_eval = ai_coach.classify_activity(
        title="YouTube",
        app_name="Google Chrome",
        domain="youtube.com",
        url="https://www.youtube.com/watch?v=AMBIG_VID99",
        allow_remote=True,
        allow_oembed=True,
    )
    assert first_eval["productivity_level"] == 2
    assert first_eval["category"] == "Education"
    assert first_eval["source"].startswith("openai:")
    assert len(openai_calls) == 1

    # Second heartbeat on the same YouTube video hits cache without consuming another OpenAI call
    second_eval = ai_coach.classify_activity(
        title="Sự sụp đổ của nền văn minh Maya cổ đại - YouTube",
        app_name="Google Chrome",
        domain="youtube.com",
        url="https://www.youtube.com/watch?v=AMBIG_VID99",
        allow_remote=True,
        allow_oembed=True,
    )
    assert second_eval["productivity_level"] == 2
    assert ai_coach.last_used_remote_call is False
    assert len(openai_calls) == 1

    direct = ai_coach.classify_youtube_url(
        url="https://www.youtube.com/watch?v=AMBIG_VID99",
        allow_oembed=True,
        prefer_ai=True,
    )
    assert direct["verdict"] == "allow_study"
    assert direct["should_block_in_focustime"] is False
