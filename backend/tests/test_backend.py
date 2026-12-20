"""Unit tests for RescueTime v4 REA Parity: 2-Level FocusTime, Daily Review Shifts & 12-Table DDL."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app, repo
from backend.app.privacy import sanitize_text, sanitize_url

client = TestClient(app)


def test_schema_sql_defines_all_6_unified_la_tables() -> None:
    from backend.app import persistence

    schema_path = Path(__file__).resolve().parents[1] / "sql" / "schema.sql"
    sql_text = schema_path.read_text(encoding="utf-8")
    assert not any(
        line.lstrip().startswith("#") for line in sql_text.splitlines()
    ), "PostgreSQL DDL must use '--' comments, never '#'"
    expected_tables = {
        "la_users",
        "la_device_tokens",
        "la_user_state",
        "la_events",
        "la_pair_sessions",
        "la_state",
    }
    found = set(
        re.findall(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([a-zA-Z0-9_]+)", sql_text, re.IGNORECASE)
    )
    assert expected_tables == found
    assert len(found) == 6
    assert "macOS / Windows / Browser" in sql_text
    assert persistence.SCHEMA_SQL.strip() == sql_text.strip()


def test_live_heartbeat_2_level_focustime_and_daily_review_shifts() -> None:
    repo.reset()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=8)

    # 1. Start Strict Level-2 FocusTime (blocks both -2 Distractions AND -1 Comms)
    ft = client.post(
        "/api/v1/focustime/start",
        json={"user_id": "rt_tester", "target_minutes": 30, "block_level": 2},
    ).json()
    assert ft["is_active"] is True
    assert ft["block_level"] == 2

    # 2. Coding in VS Code (+2) -> not blocked
    r1 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Visual Studio Code",
            "window_title": "main.swift",
            "idle_seconds": 0.2,
            "timestamp": t0.isoformat(),
        },
    ).json()
    assert r1["focustime"]["should_block"] is False

    # 3. Shifting to Zalo (-1 Comm) under Level 2 -> triggers should_block & increments shifts!
    r2 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "chat.zalo.me",
            "window_title": "Zalo Web",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=4)).isoformat(),
        },
    ).json()
    assert r2["focustime"]["should_block"] is True

    status = client.get("/api/v1/live/status", params={"user_id": "rt_tester"}).json()
    assert status["today"]["distraction_shifts_per_hour"] > 0
    assert status["today"]["comm_shifts_per_hour"] > 0
    assert status["today"]["goal_pace_message"] in {"Goal met!", "On pace", "Tight pace"}

    # 4. 1-Click macOS Permission trigger sets pending_prompt & consumes it on next heartbeat
    trig = client.post(
        "/api/v1/macos/request-permissions",
        json={"user_id": "rt_tester", "open_settings_immediately": False},
    ).json()
    assert trig["status"] == "queued"

    r3 = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "github.com",
            "window_title": "hungdata/LifeAnalytics",
            "idle_seconds": 0.1,
            "ax_trusted": True,
            "automation_status": "granted",
            "timestamp": (t0 + timedelta(seconds=6)).isoformat(),
        },
    ).json()
    assert r3["trigger_permission_prompt"] is True

    status_after = client.get("/api/v1/live/status", params={"user_id": "rt_tester"}).json()
    assert status_after["permissions"]["ax_trusted"] is True
    assert status_after["permissions"]["automation_status"] == "granted"
    assert status_after["permissions"]["pending_prompt"] is False
    assert "headline" in status_after["live_ai_suggestion"]
    assert "suggestion" in status_after["live_ai_suggestion"]

    refreshed = client.post(
        "/api/v1/ai/refresh-live-suggestion",
        json={"user_id": "rt_tester", "goal_hours": 4.0},
    ).json()
    assert refreshed["status"] == "refreshed"
    assert "headline" in refreshed["live_ai_suggestion"]

    # 5. Verify Facebook variants & YouTube Shorts trigger hard should_block under Standard Level 1
    client.post(
        "/api/v1/focustime/start",
        json={"user_id": "rt_tester", "target_minutes": 25, "block_level": 1},
    )
    for idx, fb_dom in enumerate(("facebook.com", "web.facebook.com", "m.facebook.com"), start=10):
        fb_hb = client.post(
            "/api/v1/live/heartbeat",
            json={
                "user_id": "rt_tester",
                "source": "macos_native_app",
                "app_name": "Google Chrome",
                "domain": fb_dom,
                "window_title": "Facebook",
                "url": f"https://{fb_dom}/",
                "idle_seconds": 0.1,
                "timestamp": (t0 + timedelta(seconds=idx)).isoformat(),
            },
        ).json()
        assert fb_hb["focustime"]["should_block"] is True

    rec = client.post(
        "/api/v1/focustime/record-block",
        json={"user_id": "rt_tester", "blocked_target": "facebook.com"},
    ).json()
    assert rec["focustime"]["blocked_attempts"] >= 4

    # 6. Verify macOS Chess.app (`public.app-category.board-games`), chess.com, and custom `/api/v1/focustime/blocklist`
    chess_app_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Chess",
            "app_category": "public.app-category.board-games",
            "window_title": "Human vs Computer",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=15)).isoformat(),
        },
    ).json()
    assert chess_app_hb["productivity_level"] == -2
    assert chess_app_hb["focustime"]["should_block"] is True

    chess_web_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "chess.com",
            "window_title": "Play Chess",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=17)).isoformat(),
        },
    ).json()
    assert chess_web_hb["focustime"]["should_block"] is True

    add_blk = client.post(
        "/api/v1/focustime/blocklist",
        json={"user_id": "rt_tester", "target_app_or_domain": "Music"},
    ).json()
    assert "Music" in add_blk["focustime"]["blocked_apps"]

    music_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "rt_tester",
            "source": "macos_native_app",
            "app_name": "Music",
            "window_title": "Playlist",
            "idle_seconds": 0.1,
            "timestamp": (t0 + timedelta(seconds=19)).isoformat(),
        },
    ).json()
    assert music_hb["focustime"]["should_block"] is True

    client.post("/api/v1/focustime/stop", json={"user_id": "rt_tester"})


def test_idempotent_batch_ingest_privacy_and_erasure() -> None:
    repo.reset()
    assert "xyz" not in sanitize_url("https://coursera.org/ml?access_token=xyz&w=1")
    assert "a@b.com" not in sanitize_text("Note a@b.com sk-proj1234567890abcdef")

    payload = {
        "events": [
            {
                "idempotency_key": "unit_test_idem_v4",
                "user_id": "u_batch",
                "source": "web_focus_room",
                "title": "FastAPI Architecture",
                "category": "Coding",
                "start_time": "2026-05-05T08:00:00Z",
                "end_time": "2026-05-05T09:00:00Z",
                "duration_sec": 3600,
                "tab_switches": 1,
            }
        ]
    }
    assert client.post("/api/v1/events/ingest", json=payload).json()["accepted"] == 1
    assert client.post("/api/v1/events/ingest", json=payload).json()["duplicates_skipped"] == 1
    assert (
        client.post(
            "/api/v1/privacy/erase-user-data",
            json={"user_id": "u_batch", "confirm_erasure": True},
        ).json()["deleted_events"]
        == 1
    )


def test_root_deepwork_portal_renders_bright_html() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "LifeAnalytics" in resp.text
    assert "#F7FBFF" in resp.text
    assert "/health" in resp.text
    assert "Mở bảng điều khiển chính" in resp.text
    assert "macOS, Windows" in resp.text
    assert "/assets/lifeanalytics_promo.mp4" in resp.text
    assert "/assets/lifeanalytics_intro.mp4" not in resp.text


def test_portal_intro_video_assets_endpoint() -> None:
    vid = client.get("/assets/lifeanalytics_promo.mp4")
    assert vid.status_code == 200
    assert vid.headers.get("content-type", "").startswith("video/mp4")
    assert len(vid.content) > 1000

    poster = client.get("/assets/lifeanalytics_promo_poster.jpg")
    assert poster.status_code == 200
    assert poster.headers.get("content-type", "").startswith("image/jpeg")

    assert client.get("/assets/lifeanalytics_intro.mp4").status_code == 404
    assert client.get("/assets/lifeanalytics_intro_poster.jpg").status_code == 404
    assert client.get("/assets/unknown.mp4").status_code == 404
    assert client.get("/assets/..%2F..%2F.env").status_code == 404


def test_api_key_guard_only_when_configured(monkeypatch) -> None:
    monkeypatch.delenv("LIFE_API_KEY", raising=False)
    assert client.get("/api/v1/goals").status_code == 200

    monkeypatch.setenv("LIFE_API_KEY", "s3cret-key")
    assert client.get("/api/v1/goals").status_code == 401
    assert client.get("/api/v1/goals", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/v1/goals", headers={"X-API-Key": "s3cret-key"}).status_code == 200
    # Health check & portal stay public for Render health probes
    assert client.get("/health").status_code == 200
    assert client.get("/health").json()["api_key_required"] is True


def test_persistence_snapshot_roundtrip_restores_datetimes_and_tuples() -> None:
    from backend.app.persistence import STATE_FIELDS, dumps_state, loads_state

    now = datetime.now(timezone.utc)
    state = {f: {} for f in STATE_FIELDS}
    state["open_sessions"] = {
        "u1": {"sig": ("code", "", "main.py"), "start_dt": now, "end_dt": now, "duration_sec": 4.0}
    }
    state["focustime_by_user"] = {"u1": {"is_active": True, "ends_at": now + timedelta(minutes=5)}}
    restored = loads_state(dumps_state(state))
    sess = restored["open_sessions"]["u1"]
    assert sess["sig"] == ("code", "", "main.py")
    assert sess["start_dt"] == now
    assert restored["focustime_by_user"]["u1"]["ends_at"] == now + timedelta(minutes=5)


def test_api_key_401_includes_cors_headers_and_cloud_dashboard_not_blocked(monkeypatch) -> None:
    repo.reset()
    monkeypatch.setenv("LIFE_API_KEY", "s3cret-key")
    resp = client.get("/api/v1/goals", headers={"Origin": "https://focus-time.streamlit.app"})
    assert resp.status_code == 401
    assert resp.headers.get("access-control-allow-origin") == "*"

    monkeypatch.setenv("STREAMLIT_DASHBOARD_URL", "https://focus-time.streamlit.app")
    hdrs = {"X-API-Key": "s3cret-key"}
    client.post(
        "/api/v1/focustime/start",
        headers=hdrs,
        json={"user_id": "cloud_tester", "target_minutes": 30, "block_level": 2},
    )
    hb = client.post(
        "/api/v1/live/heartbeat",
        headers=hdrs,
        json={
            "user_id": "cloud_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "focus-time.streamlit.app",
            "window_title": "Dashboard",
            "url": "https://focus-time.streamlit.app/",
            "idle_seconds": 0.0,
        },
    )
    assert hb.status_code == 200
    assert hb.json()["focustime"]["should_block"] is False


def test_postgres_snapshot_store_flush_and_load_roundtrip(monkeypatch) -> None:
    import json
    import sys
    import types

    from backend.app.main import RescueTimeStateRepository
    from backend.app.persistence import PostgresSnapshotStore, build_store_from_env

    # 1. Env parsing, postgres:// normalization, and pooled vs unpooled resolution
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_UNPOOLED", raising=False)
    assert build_store_from_env() is None
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@ep-cool-pooler.neon.tech/neondb?sslmode=require")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require")
    monkeypatch.delenv("LIFE_DISABLE_PERSISTENCE", raising=False)
    store = build_store_from_env()
    assert store is not None
    assert store.dsn.startswith("postgresql://")
    assert store.unpooled_dsn.startswith("postgresql://")
    assert store.has_separate_unpooled is True
    monkeypatch.setenv("LIFE_DISABLE_PERSISTENCE", "1")
    assert build_store_from_env() is None

    # 2. Fake psycopg2 backed by in-memory dicts simulating Neon tables
    events_table: dict[str, dict[str, object]] = {}
    state_table: dict[str, str] = {}

    class FakeJson:
        def __init__(self, adapted):
            self.adapted = adapted

    class FakeCursor:
        def __init__(self) -> None:
            self._rows: list[tuple[object, ...]] = []

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def execute(self, sql: str, params=None) -> None:
            if "SELECT idempotency_key, payload FROM la_events" in sql:
                self._rows = [(k, v) for k, v in events_table.items()]
            elif "SELECT payload FROM la_state" in sql:
                raw = state_table.get("repo")
                self._rows = [(json.loads(raw),)] if raw else []
            elif "DELETE FROM la_events" in sql:
                for k in params[0]:
                    events_table.pop(k, None)
            elif "INSERT INTO la_state" in sql:
                state_table["repo"] = params[0]

        def fetchall(self):
            return list(self._rows)

        def fetchone(self):
            return self._rows[0] if self._rows else None

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def cursor(self) -> FakeCursor:
            return FakeCursor()

        def close(self) -> None:
            return None

    def fake_execute_values(_cur, _sql: str, rows) -> None:
        for idem, _uid, _st, payload_json in rows:
            events_table[idem] = dict(payload_json.adapted)

    connected_dsns: list[str] = []

    def fake_connect(dsn: str, **_kw) -> FakeConn:
        connected_dsns.append(dsn)
        return FakeConn()

    fake_psycopg2 = types.ModuleType("psycopg2")
    fake_psycopg2.connect = fake_connect
    fake_extras = types.ModuleType("psycopg2.extras")
    fake_extras.Json = FakeJson
    fake_extras.execute_values = fake_execute_values
    monkeypatch.setitem(sys.modules, "psycopg2", fake_psycopg2)
    monkeypatch.setitem(sys.modules, "psycopg2.extras", fake_extras)

    src_repo = RescueTimeStateRepository()
    now = datetime.now(timezone.utc)
    src_repo.events_by_key["k1"] = {
        "idempotency_key": "k1",
        "user_id": "u1",
        "start_time": now.isoformat(),
        "productivity_level": 2,
        "category": "Coding",
        "duration_sec": 120.0,
    }
    src_repo.open_sessions["u1"] = {
        "idempotency_key": "k2",
        "sig": ("code", "", "app.py"),
        "source": "macos_native_app",
        "app_name": "Code",
        "domain": "",
        "title": "app.py",
        "url": "",
        "category": "Coding",
        "productivity_level": 2,
        "start_dt": now,
        "end_dt": now,
        "last_seen_dt": now,
        "duration_sec": 6.0,
    }
    src_repo.goals.append({"user_id": "u1", "title": "Deep Work", "target_study_hours": 4.0, "is_completed": False})

    writer = PostgresSnapshotStore("postgresql://pooled-ep", unpooled_dsn="postgresql://direct-ep")
    assert writer.flush(src_repo) == {"upserted": 1, "deleted": 0, "state": 1}
    assert connected_dsns[-1] == "postgresql://pooled-ep"
    assert writer.flush(src_repo) == {"upserted": 0, "deleted": 0, "state": 0}

    # Update + delete flow
    src_repo.events_by_key["k1"]["productivity_level"] = 1
    assert writer.flush(src_repo) == {"upserted": 1, "deleted": 0, "state": 0}
    del src_repo.events_by_key["k1"]
    assert writer.flush(src_repo) == {"upserted": 0, "deleted": 1, "state": 0}
    assert events_table == {}

    # Re-insert and load into a brand-new repository (simulating Render restart after sleep)
    src_repo.events_by_key["k1"] = {
        "idempotency_key": "k1",
        "user_id": "u1",
        "start_time": now.isoformat(),
        "productivity_level": 2,
        "category": "Coding",
        "duration_sec": 90.0,
    }
    writer.flush(src_repo)

    restored_repo = RescueTimeStateRepository()
    loader = PostgresSnapshotStore("postgresql://pooled-ep", unpooled_dsn="postgresql://direct-ep")
    connected_dsns.clear()
    assert loader.load_into(restored_repo) == 1
    assert connected_dsns == ["postgresql://direct-ep", "postgresql://pooled-ep"]
    assert restored_repo.events_by_key["k1"]["duration_sec"] == 90.0
    assert restored_repo.open_sessions["u1"]["sig"] == ("code", "", "app.py")
    assert restored_repo.open_sessions["u1"]["start_dt"] == now
    assert len(restored_repo.goals) == 1


def test_load_local_env_files_prefers_env_local_over_dotenv_without_clobbering_env(tmp_path: Path, monkeypatch) -> None:
    from backend.app.persistence import load_local_env_files

    monkeypatch.delenv("LA_ENV_A", raising=False)
    monkeypatch.delenv("LA_ENV_B", raising=False)
    monkeypatch.setenv("LA_ENV_C", "from-process")

    (tmp_path / ".env").write_text('LA_ENV_A="from-dotenv"\nLA_ENV_B="from-dotenv"\nLA_ENV_C="stale"\n', encoding="utf-8")
    (tmp_path / ".env.local").write_text('LA_ENV_A="from-env-local"\n', encoding="utf-8")

    loaded = load_local_env_files(repo_root=tmp_path)
    assert loaded == [".env.local", ".env"]
    import os

    assert os.environ["LA_ENV_A"] == "from-env-local"
    assert os.environ["LA_ENV_B"] == "from-dotenv"
    assert os.environ["LA_ENV_C"] == "from-process"


def test_multi_user_google_session_device_token_and_cross_user_isolation(monkeypatch) -> None:
    repo.reset()
    monkeypatch.setenv("LIFE_API_KEY", "bff-admin-secret")
    admin_hdr = {"X-API-Key": "bff-admin-secret"}

    # 1. Exchange two distinct Google identities -> distinct isolated user_ids & session tokens
    s_alice = client.post(
        "/api/v1/auth/session",
        headers=admin_hdr,
        json={"provider": "google", "subject": "sub_alice_1", "email": "alice@example.com", "display_name": "Alice"},
    )
    assert s_alice.status_code == 200
    alice = s_alice.json()
    alice_hdr = {"Authorization": f"Bearer {alice['session_token']}"}

    s_bob = client.post(
        "/api/v1/auth/session",
        headers=admin_hdr,
        json={"provider": "google", "subject": "sub_bob_2", "email": "bob@example.com", "display_name": "Bob"},
    )
    assert s_bob.status_code == 200
    bob = s_bob.json()
    bob_hdr = {"Authorization": f"Bearer {bob['session_token']}"}
    assert alice["user_id"] != bob["user_id"]

    # Scoped session token cannot mint another user's session via /auth/session
    assert (
        client.post(
            "/api/v1/auth/session",
            headers=alice_hdr,
            json={"provider": "google", "subject": "sub_bob_2", "email": "bob@example.com"},
        ).status_code
        == 403
    )

    # 2. Alice creates a Device Token (la_dev_...) and uses it for heartbeat
    dt_resp = client.post(
        "/api/v1/auth/device-tokens",
        headers=alice_hdr,
        json={"device_name": "Alice MacBook"},
    )
    assert dt_resp.status_code == 200
    dev_token = dt_resp.json()["token"]
    dev_id = dt_resp.json()["token_id"]
    assert dev_token.startswith("la_dev_")

    # Even if client sends default user_id="local_user", token scopes strictly to Alice's user_id
    hb_alice = client.post(
        "/api/v1/live/heartbeat",
        headers={"Authorization": f"Bearer {dev_token}"},
        json={
            "user_id": "local_user",
            "source": "macos_native_app",
            "app_name": "Visual Studio Code",
            "window_title": "alice_secret.py",
            "idle_seconds": 0.0,
        },
    )
    assert hb_alice.status_code == 200
    assert hb_alice.json()["user_id"] == alice["user_id"]

    # 3. Cross-user isolation: Alice cannot read Bob's status or forge Bob's user_id
    assert client.get(f"/api/v1/live/status?user_id={bob['user_id']}", headers=alice_hdr).status_code == 403
    assert client.get("/api/v1/live/status", headers=bob_hdr).json()["today"]["total_active_sec"] == 0.0
    assert client.get("/api/v1/live/status", headers=alice_hdr).json()["today"]["total_active_sec"] > 0.0

    # 4. Revoking Alice's Device Token immediately rejects further calls (401)
    assert client.delete(f"/api/v1/auth/device-tokens/{dev_id}", headers=alice_hdr).status_code == 200
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {dev_token}"}).status_code
        == 401
    )


def test_openai_daily_quota_per_user_and_custom_key_bypass(monkeypatch) -> None:
    repo.reset()
    monkeypatch.setenv("LIFE_API_KEY", "bff-admin-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-shared-server-test")
    monkeypatch.delenv("OPENAI_DAILY_LIMIT_LIVE_NUDGE", raising=False)
    monkeypatch.delenv("OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY", raising=False)
    monkeypatch.delenv("OPENAI_DAILY_LIMIT_INSIGHTS", raising=False)
    monkeypatch.delenv("OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY", raising=False)
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_PER_USER", "1")
    admin_hdr = {"X-API-Key": "bff-admin-secret"}

    alice = client.post(
        "/api/v1/auth/session",
        headers=admin_hdr,
        json={"provider": "google", "subject": "quota_alice", "email": "qa@example.com"},
    ).json()
    bob = client.post(
        "/api/v1/auth/session",
        headers=admin_hdr,
        json={"provider": "google", "subject": "quota_bob", "email": "qb@example.com"},
    ).json()
    alice_hdr = {"Authorization": f"Bearer {alice['session_token']}"}
    bob_hdr = {"Authorization": f"Bearer {bob['session_token']}"}

    # Mock remote OpenAI HTTP POST so test runs offline and deterministic
    import requests as req_mod
    from ml_engine.openai_service import OpenAIStudyCoach

    OpenAIStudyCoach._shared_cache.clear()
    calls: list[str] = []

    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "choices": [
                    {
                        "message": {
                            "content": '{"headline":"Tập trung tốt","suggestion":"Tiếp tục 20p.","recommended_action":"keep_going"}'
                        }
                    }
                ]
            }

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
        calls.append(headers.get("Authorization", ""))
        return FakeResp()

    monkeypatch.setattr(req_mod, "post", fake_post)

    # 1st call for Alice uses shared key -> consumes 1/1 live_nudge quota only
    r1 = client.post("/api/v1/ai/refresh-live-suggestion", headers=alice_hdr, json={"goal_hours": 4.0})
    assert r1.status_code == 200
    assert r1.json()["quota_exceeded"] is False
    q1 = r1.json()["ai_quota"]
    assert q1["feature"] == "live_nudge"
    assert q1["daily_limit"] == 1
    assert q1["used_today"] == 1
    assert q1["remaining"] == 0
    assert q1["buckets"]["live_nudge"] == {"daily_limit": 1, "used_today": 1, "remaining": 0}
    assert q1["buckets"]["heartbeat_classify"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}
    assert q1["buckets"]["insights"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}
    assert q1["buckets"]["youtube_classify"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}
    assert len(calls) == 1

    # 2nd call for Alice without own key -> live_nudge quota exceeded, falls back without calling OpenAI
    r2 = client.post("/api/v1/ai/refresh-live-suggestion", headers=alice_hdr, json={"goal_hours": 4.0})
    assert r2.status_code == 200
    assert r2.json()["quota_exceeded"] is True
    assert r2.json()["live_ai_suggestion"]["provider"] == "rule_fallback"
    assert len(calls) == 1

    # Alice bringing her own X-OpenAI-Api-Key bypasses shared quota and deducts zero buckets
    r3 = client.post(
        "/api/v1/ai/refresh-live-suggestion",
        headers={**alice_hdr, "X-OpenAI-Api-Key": "sk-alice-own-key"},
        json={"goal_hours": 4.0},
    )
    assert r3.status_code == 200
    assert r3.json()["quota_exceeded"] is False
    assert r3.json()["ai_quota"]["buckets"]["live_nudge"]["used_today"] == 1
    assert r3.json()["ai_quota"]["buckets"]["heartbeat_classify"]["used_today"] == 0
    assert r3.json()["ai_quota"]["buckets"]["insights"]["used_today"] == 0
    assert r3.json()["ai_quota"]["buckets"]["youtube_classify"]["used_today"] == 0
    assert calls[-1] == "Bearer sk-alice-own-key"

    # Bob still has his own independent 1/1 live_nudge quota
    rb = client.post("/api/v1/ai/refresh-live-suggestion", headers=bob_hdr, json={"goal_hours": 4.0})
    assert rb.status_code == 200
    assert rb.json()["quota_exceeded"] is False
    assert rb.json()["ai_quota"]["feature"] == "live_nudge"
    assert rb.json()["ai_quota"]["remaining"] == 0


def test_pkce_pair_session_google_approval_and_one_time_claim(monkeypatch) -> None:
    import hashlib

    repo.reset()
    monkeypatch.setenv("LIFE_API_KEY", "bff-admin-secret")
    monkeypatch.setenv("AUTH_SECRET", "pair-signing-secret-for-tests-32chars")
    admin_hdr = {"X-API-Key": "bff-admin-secret"}

    alice = client.post(
        "/api/v1/auth/session",
        headers=admin_hdr,
        json={"provider": "google", "subject": "pair_alice", "email": "alice@gmail.com", "display_name": "Alice"},
    ).json()
    alice_hdr = {"Authorization": f"Bearer {alice['session_token']}"}

    pair_code = "K9M2X4P8"
    verifier = "super_secret_pkce_verifier_1234567890"
    challenge = hashlib.sha256(verifier.encode("utf-8")).hexdigest()

    # 1. Public device calls init (unauthenticated)
    r_init = client.post(
        "/api/v1/auth/pair-sessions/init",
        json={"pair_code": pair_code, "claim_challenge": challenge, "device_name": "Alice MacBook"},
    )
    assert r_init.status_code == 200
    assert r_init.json()["status"] == "pending"

    # 2. Poll before user signs in on Google -> still pending
    r_pending = client.post(
        "/api/v1/auth/pair-sessions/claim",
        json={"pair_code": pair_code, "claim_verifier": verifier},
    )
    assert r_pending.status_code == 200
    assert r_pending.json()["status"] == "pending"

    # 3. Unauthenticated caller cannot approve
    r_unauth_approve = client.post(
        "/api/v1/auth/pair-sessions/approve",
        json={"pair_code": pair_code, "claim_challenge": challenge},
    )
    assert r_unauth_approve.status_code == 401

    # 4. Signed-in Google user approves pairing -> mints scoped Device Token
    r_approve = client.post(
        "/api/v1/auth/pair-sessions/approve",
        headers=alice_hdr,
        json={"user_id": alice["user_id"], "pair_code": pair_code, "claim_challenge": challenge},
    )
    assert r_approve.status_code == 200
    assert r_approve.json()["status"] == "approved"

    # 5. Wrong PKCE verifier gets HTTP 403 and never reveals Device Token
    r_wrong = client.post(
        "/api/v1/auth/pair-sessions/claim",
        json={"pair_code": pair_code, "claim_verifier": "wrong_verifier_attacker_attempt"},
    )
    assert r_wrong.status_code == 403

    # 6. Legitimate device with matching verifier claims the la_dev_... token once
    r_claim = client.post(
        "/api/v1/auth/pair-sessions/claim",
        json={"pair_code": pair_code, "claim_verifier": verifier},
    )
    assert r_claim.status_code == 200
    claimed = r_claim.json()
    assert claimed["status"] == "approved"
    assert claimed["device_token"].startswith("la_dev_")
    assert claimed["user_id"] == alice["user_id"]
    assert claimed["email"] == "alice@gmail.com"

    # 7. Single-use enforcement: replay claim returns 410 Gone
    r_replay = client.post(
        "/api/v1/auth/pair-sessions/claim",
        json={"pair_code": pair_code, "claim_verifier": verifier},
    )
    assert r_replay.status_code == 410

    # 8. Claimed token actually authenticates /api/v1/auth/me as Alice
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {claimed['device_token']}"})
    assert me.status_code == 200
    assert me.json()["user_id"] == alice["user_id"]
    assert me.json()["email"] == "alice@gmail.com"


def test_focustime_exempts_safe_search_and_deep_work_time_shield_without_env(monkeypatch) -> None:
    repo.reset()
    monkeypatch.delenv("LIFE_API_KEY", raising=False)
    monkeypatch.delenv("STREAMLIT_DASHBOARD_URL", raising=False)

    t0 = datetime.now(timezone.utc) - timedelta(seconds=20)
    ft = client.post(
        "/api/v1/focustime/start",
        json={"user_id": "fp_tester", "target_minutes": 30, "block_level": 2},
    ).json()
    assert ft["is_active"] is True
    assert ft["block_level"] == 2

    safe_cases = [
        ("google.com", "facebook - Google Search", "https://www.google.com/search?q=facebook", 0),
        ("www.google.com", "tiktok - Google Search", "https://www.google.com/search?q=tiktok", 0),
        ("google.com.vn", "instagram - Google Search", "https://www.google.com.vn/search?q=instagram", 0),
        (
            "deep-work-time.streamlit.app",
            "Đã giữ nhịp làm việc sâu trước facebook.com",
            "https://deep-work-time.streamlit.app/?focustime_blocked=1&domain=facebook.com",
            1,
        ),
        (
            "deep-work-time.streamlit.app",
            "Deep Work Sanctuary",
            "https://deep-work-time.streamlit.app/",
            1,
        ),
        ("github.com", "facebook/react", "https://github.com/facebook/react", 2),
    ]

    for idx, (dom, title, url, min_level) in enumerate(safe_cases, start=1):
        resp = client.post(
            "/api/v1/live/heartbeat",
            json={
                "user_id": "fp_tester",
                "source": "macos_native_app",
                "app_name": "Google Chrome",
                "domain": dom,
                "window_title": title,
                "url": url,
                "idle_seconds": 0.0,
                "timestamp": (t0 + timedelta(seconds=idx * 2)).isoformat(),
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["productivity_level"] >= min_level, f"Unexpected level for {dom}: {body}"
        assert body["focustime"]["should_block"] is False, f"False-positive block on {dom}: {body}"
        assert body["focustime"]["blocked_attempts"] == 0

    fb_resp = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "fp_tester",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "facebook.com",
            "window_title": "Facebook",
            "url": "https://facebook.com/",
            "idle_seconds": 0.0,
            "timestamp": (t0 + timedelta(seconds=18)).isoformat(),
        },
    )
    assert fb_resp.status_code == 200
    fb_body = fb_resp.json()
    assert fb_body["productivity_level"] == -2
    assert fb_body["focustime"]["should_block"] is True
    assert fb_body["focustime"]["blocked_attempts"] == 1

    client.post("/api/v1/focustime/stop", json={"user_id": "fp_tester"})


def test_windows_native_app_heartbeat_permissions_focustime_and_live_nudge() -> None:
    repo.reset()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=12)

    ft = client.post(
        "/api/v1/focustime/start",
        json={"user_id": "win_tester", "target_minutes": 45, "block_level": 2},
    ).json()
    assert ft["is_active"] is True
    assert ft["block_level"] == 2

    # 1. Visual Studio (`devenv.exe`) with Windows user path in title -> +2 Coding, PII path redacted, not blocked
    r_vs = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "win_tester",
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "devenv.exe",
            "app_category": "windows.category.developer",
            "window_title": r"C:\Users\nguyen_van\source\repos\LifeAnalytics\Program.cs - Microsoft Visual Studio",
            "idle_seconds": 0.3,
            "uia_available": True,
            "ax_trusted": True,
            "automation_status": "uia_ready",
            "timestamp": t0.isoformat(),
        },
    )
    assert r_vs.status_code == 200
    vs_body = r_vs.json()
    assert vs_body["productivity_level"] == 2
    assert vs_body["category"] == "Coding"
    assert vs_body["focustime"]["should_block"] is False

    status = client.get("/api/v1/live/status", params={"user_id": "win_tester"}).json()
    assert status["current_activity"]["source"] == "windows_native_app"
    assert status["current_activity"]["os_platform"] == "windows"
    assert "nguyen_van" not in status["current_activity"]["title"]
    assert "C:\\Users\\[REDACTED_USER]\\" in status["current_activity"]["title"]
    assert status["permissions"]["os_platform"] == "windows"
    assert status["permissions"]["uia_available"] is True
    assert status["permissions"]["ax_trusted"] is True
    assert status["permissions"]["automation_status"] == "uia_ready"
    assert status["permissions"]["pending_prompt"] is False
    assert status["live_ai_suggestion"]["os_label"] == "Windows"

    # 2. Windows game (`Valorant.exe` / `windows.category.games`) -> -2 Entertainment, blocked under FocusTime
    r_game = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "win_tester",
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "VALORANT-Win64-Shipping.exe",
            "app_category": "windows.category.games",
            "window_title": "VALORANT",
            "idle_seconds": 0.1,
            "uia_available": True,
            "timestamp": (t0 + timedelta(seconds=4)).isoformat(),
        },
    ).json()
    assert r_game["productivity_level"] == -2
    assert r_game["category"] == "Entertainment"
    assert r_game["focustime"]["should_block"] is True

    # 3. Microsoft Teams (`ms-teams.exe`) -> +1 Productivity, blocked as comm under Strict Level 2
    r_teams = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "win_tester",
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "ms-teams.exe",
            "app_category": "windows.category.communication",
            "window_title": "Sprint Planning | Microsoft Teams",
            "idle_seconds": 0.2,
            "timestamp": (t0 + timedelta(seconds=8)).isoformat(),
        },
    ).json()
    assert r_teams["productivity_level"] == 1
    assert r_teams["category"] == "Productivity"
    assert r_teams["focustime"]["should_block"] is True

    client.post("/api/v1/focustime/stop", json={"user_id": "win_tester"})


def test_cross_platform_desktop_request_permissions_endpoint(monkeypatch) -> None:
    import subprocess
    import sys

    repo.reset()
    now_utc = datetime.now(timezone.utc)

    # 1. Active Windows native app polling -> resolves "windows" from heartbeat, queues prompt, skips fallback launch
    client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "perm_win_live",
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "WindowsTerminal.exe",
            "window_title": "PowerShell 7",
            "uia_available": False,
            "automation_status": "degraded",
            "timestamp": now_utc.isoformat(),
        },
    )
    trig_live = client.post(
        "/api/v1/desktop/request-permissions",
        json={"user_id": "perm_win_live", "os_platform": "auto", "open_settings_immediately": True},
    )
    assert trig_live.status_code == 200
    assert trig_live.json() == {
        "status": "queued",
        "user_id": "perm_win_live",
        "os_platform": "windows",
        "settings_uri": "ms-settings:privacy-appdiagnostics",
        "native_app_polling": True,
        "opened_settings_fallback": False,
    }
    st_queued = client.get("/api/v1/live/status", params={"user_id": "perm_win_live"}).json()
    assert st_queued["permissions"]["pending_prompt"] is True

    next_hb = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "perm_win_live",
            "source": "windows_native_app",
            "os_platform": "windows",
            "app_name": "WindowsTerminal.exe",
            "window_title": "PowerShell 7",
            "uia_available": True,
            "automation_status": "uia_ready",
            "timestamp": (now_utc + timedelta(seconds=2)).isoformat(),
        },
    ).json()
    assert next_hb["trigger_permission_prompt"] is True
    assert next_hb["permission_settings_uri"] == "ms-settings:privacy-appdiagnostics"
    st_cleared = client.get("/api/v1/live/status", params={"user_id": "perm_win_live"}).json()
    assert st_cleared["permissions"]["pending_prompt"] is False
    assert st_cleared["permissions"]["uia_available"] is True

    # 2. No native app polling on win32 host -> opens direct `ms-settings:privacy-appdiagnostics` fallback
    launched_cmds: list[list[str]] = []

    def fake_popen(cmd, **_kwargs):
        launched_cmds.append(list(cmd))

        class _DummyProc:
            pid = 4321

        return _DummyProc()

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    trig_cold_win = client.post(
        "/api/v1/desktop/request-permissions",
        json={"user_id": "perm_win_cold", "os_platform": "auto", "open_settings_immediately": True},
    ).json()
    assert trig_cold_win == {
        "status": "queued",
        "user_id": "perm_win_cold",
        "os_platform": "windows",
        "settings_uri": "ms-settings:privacy-appdiagnostics",
        "native_app_polling": False,
        "opened_settings_fallback": True,
    }
    assert any("ms-settings:privacy-appdiagnostics" in arg for arg in launched_cmds[-1])

    trig_taskbar_win = client.post(
        "/api/v1/desktop/request-permissions",
        json={
            "user_id": "perm_win_cold",
            "os_platform": "windows",
            "open_settings_immediately": True,
            "target_pane": "taskbar",
        },
    ).json()
    assert trig_taskbar_win["settings_uri"] == "ms-settings:taskbar"
    assert any("ms-settings:taskbar" in arg for arg in launched_cmds[-1])

    # 3. Explicit macos fallback on darwin host -> opens Privacy_Automation System Settings
    monkeypatch.setattr(sys, "platform", "darwin")
    trig_cold_mac = client.post(
        "/api/v1/desktop/request-permissions",
        json={"user_id": "perm_mac_cold", "os_platform": "macos", "open_settings_immediately": True},
    ).json()
    assert trig_cold_mac["os_platform"] == "macos"
    assert trig_cold_mac["opened_settings_fallback"] is True
    assert any("Privacy_Automation" in arg for arg in launched_cmds[-1])


def test_windows_pii_path_redaction_and_credential_manager_exclusion() -> None:
    from backend.app.privacy import is_excluded_web_source

    repo.reset()
    samples = [
        (r"Editing C:\Users\alice\Documents\notes.md - Notepad++", "alice"),
        (r"D:\Users\bob_dev\AppData\Roaming\LifeAnalytics\config.json", "bob_dev"),
        ("VS Code - C:/Users/carol99/workspace/api_server.py", "carol99"),
        (r"\\?\C:\Users\dave_admin\secrets\token.txt", "dave_admin"),
        (r"\\FILESRV01\c$\Users\eve_ops\finance.xlsx", "eve_ops"),
        (r"\Device\HarddiskVolume3\Users\frank_sec\audit.log", "frank_sec"),
    ]
    for raw, secret_user in samples:
        cleaned = sanitize_text(raw)
        assert secret_user not in cleaned, f"Leaked {secret_user} in {cleaned}"
        assert "C:\\Users\\[REDACTED_USER]\\" in cleaned

    clean_file_url = sanitize_url("file:///C:/Users/alice/Documents/algorithm.pdf")
    assert "alice" not in clean_file_url
    assert "[REDACTED_USER]" in clean_file_url

    for app_name, win_title in (
        ("CredentialUIBroker.exe", "Windows Security"),
        ("explorer.exe", "Credential Manager"),
        ("KeePass.exe", "Database.kdbx - KeePass"),
        ("ApplicationFrameHost.exe", "Microsoft Authenticator"),
        ("control.exe", "Quản lý thông tin xác thực"),
    ):
        assert is_excluded_web_source(win_title, "", app_name) is True
        hb = client.post(
            "/api/v1/live/heartbeat",
            json={
                "user_id": "win_priv_user",
                "source": "windows_native_app",
                "os_platform": "windows",
                "app_name": app_name,
                "window_title": win_title,
                "idle_seconds": 0.0,
            },
        )
        assert hb.status_code == 200
        assert hb.json()["status"] == "ignored_privacy_blacklist"


def test_focustime_youtube_per_link_study_allowed_and_gaming_blocked() -> None:
    repo.reset()
    t0 = datetime(2026, 12, 8, 2, 0, 0, tzinfo=timezone.utc)

    client.post(
        "/api/v1/focustime/start",
        json={"user_id": "yt_student", "target_minutes": 30, "block_level": 1},
    )

    # Even if user previously submitted bare 'youtube.com' to custom blocklist, study videos must remain accessible
    blk_res = client.post(
        "/api/v1/focustime/blocklist",
        json={"user_id": "yt_student", "target_app_or_domain": "youtube.com"},
    ).json()
    assert blk_res["target"] == "youtube.com/shorts"

    # 1. Opening YouTube Home to search for lessons -> NOT blocked
    hb_home = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "yt_student",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "youtube.com",
            "window_title": "YouTube",
            "url": "https://www.youtube.com/",
            "idle_seconds": 0.2,
            "timestamp": t0.isoformat(),
        },
    ).json()
    assert hb_home["focustime"]["should_block"] is False

    # 2. Watching a Gaming YouTube link -> BLOCKED with video-scoped dynamic_block_key
    hb_game = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "yt_student",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "youtube.com",
            "window_title": "Valorant Highlight Thách Đấu - YouTube",
            "url": "https://www.youtube.com/watch?v=GAME9998887",
            "idle_seconds": 0.2,
            "timestamp": (t0 + timedelta(seconds=3)).isoformat(),
        },
    ).json()
    assert hb_game["productivity_level"] == -2
    assert hb_game["focustime"]["should_block"] is True
    assert hb_game["focustime"]["blocked_target"] == "youtube.com/watch?v=GAME9998887"
    assert hb_game["focustime"]["dynamic_block_key"] == "yt:v:game9998887"

    # 3. Switching right afterward to a Study YouTube link -> ALLOWED (+2 Education)
    hb_study = client.post(
        "/api/v1/live/heartbeat",
        json={
            "user_id": "yt_student",
            "source": "macos_native_app",
            "app_name": "Google Chrome",
            "domain": "youtube.com",
            "window_title": "Bài giảng Giải tích 1: Giới hạn và Liên tục - YouTube",
            "url": "https://www.youtube.com/watch?v=STUDY111222",
            "idle_seconds": 0.2,
            "timestamp": (t0 + timedelta(seconds=6)).isoformat(),
        },
    ).json()
    assert hb_study["productivity_level"] == 2
    assert hb_study["focustime"]["should_block"] is False

    # 4. Direct `/api/v1/ai/classify-youtube` endpoint
    cls_study = client.post(
        "/api/v1/ai/classify-youtube",
        json={
            "user_id": "yt_student",
            "url": "https://www.youtube.com/watch?v=STUDY111222",
            "window_title": "Full Course Python & FastAPI cho người mới",
        },
    )
    assert cls_study.status_code == 200
    assert cls_study.json()["should_block_in_focustime"] is False
    assert cls_study.json()["verdict"] == "allow_study"

    cls_game = client.post(
        "/api/v1/ai/classify-youtube",
        json={
            "user_id": "yt_student",
            "url": "https://www.youtube.com/watch?v=GAME9998887",
            "window_title": "Liên Quân Mobile Leo Rank Cao Thủ Gameplay",
        },
    )
    assert cls_game.status_code == 200
    assert cls_game.json()["should_block_in_focustime"] is True
    assert cls_game.json()["verdict"] == "block_distraction"


def test_ai_quota_default_limits_and_endpoint_features(monkeypatch) -> None:
    repo.reset()
    monkeypatch.setenv("LIFE_API_KEY", "bff-admin-secret")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for var in (
        "OPENAI_DAILY_LIMIT_PER_USER",
        "OPENAI_DAILY_LIMIT_LIVE_NUDGE",
        "OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY",
        "OPENAI_DAILY_LIMIT_INSIGHTS",
        "OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY",
    ):
        monkeypatch.delenv(var, raising=False)

    health = client.get("/health").json()
    assert health["openai_daily_limit_per_user"] == 40
    assert health["openai_daily_limits"] == {
        "live_nudge": 40,
        "heartbeat_classify": 100,
        "insights": 100,
        "youtube_classify": 100,
    }

    sess = client.post(
        "/api/v1/auth/session",
        headers={"X-API-Key": "bff-admin-secret"},
        json={"provider": "google", "subject": "defaults_user", "email": "defaults@example.com"},
    ).json()
    hdr = {"Authorization": f"Bearer {sess['session_token']}"}
    expected_buckets = {
        "live_nudge": {"daily_limit": 40, "used_today": 0, "remaining": 40},
        "heartbeat_classify": {"daily_limit": 100, "used_today": 0, "remaining": 100},
        "insights": {"daily_limit": 100, "used_today": 0, "remaining": 100},
        "youtube_classify": {"daily_limit": 100, "used_today": 0, "remaining": 100},
    }
    assert sess["ai_quota"]["feature"] == "live_nudge"
    assert sess["ai_quota"]["daily_limit"] == 40
    assert sess["ai_quota"]["buckets"] == expected_buckets

    me_q = client.get("/api/v1/auth/me", headers=hdr).json()["ai_quota"]
    assert me_q["feature"] == "live_nudge"
    assert me_q["buckets"] == expected_buckets

    live_q = client.get("/api/v1/live/status", headers=hdr).json()["ai_quota"]
    assert live_q["feature"] == "live_nudge"
    assert live_q["buckets"] == expected_buckets

    ins_q = client.post(
        "/api/v1/ai/insights",
        headers=hdr,
        json={"study_hours": 2.0, "study_goal_hours": 4.0, "avg_session_min": 30.0},
    ).json()["ai_quota"]
    assert ins_q["feature"] == "insights"
    assert ins_q["daily_limit"] == 100
    assert ins_q["remaining"] == 100

    yt_q = client.post(
        "/api/v1/ai/classify-youtube",
        headers=hdr,
        json={"url": "https://www.youtube.com/watch?v=DEFAULT1234", "window_title": "Bài giảng toán"},
    ).json()["ai_quota"]
    assert yt_q["feature"] == "youtube_classify"
    assert yt_q["daily_limit"] == 100
    assert yt_q["remaining"] == 100

    # Explicit OPENAI_DAILY_LIMIT_LIVE_NUDGE overrides legacy OPENAI_DAILY_LIMIT_PER_USER
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_PER_USER", "5")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_LIVE_NUDGE", "12")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY", "55")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_INSIGHTS", "66")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY", "77")
    status = repo.get_ai_quota_status(sess["user_id"], feature="live_nudge")
    assert status["buckets"]["live_nudge"]["daily_limit"] == 12
    assert status["buckets"]["heartbeat_classify"]["daily_limit"] == 55
    assert status["buckets"]["insights"]["daily_limit"] == 66
    assert status["buckets"]["youtube_classify"]["daily_limit"] == 77


def test_ai_quota_bucket_isolation_across_endpoints(monkeypatch) -> None:
    import json as json_mod
    import requests as req_mod
    from ml_engine.openai_service import OpenAIStudyCoach

    repo.reset()
    OpenAIStudyCoach._shared_cache.clear()
    monkeypatch.setenv("LIFE_API_KEY", "bff-admin-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-shared-server-test")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_LIVE_NUDGE", "1")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY", "1")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_INSIGHTS", "2")
    monkeypatch.setenv("OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY", "2")

    sess = client.post(
        "/api/v1/auth/session",
        headers={"X-API-Key": "bff-admin-secret"},
        json={"provider": "google", "subject": "iso_user", "email": "iso@example.com"},
    ).json()
    uid = sess["user_id"]
    hdr = {"Authorization": f"Bearer {sess['session_token']}"}
    remote_calls: list[str] = []

    class FakeResp:
        def __init__(self, content: str) -> None:
            self._content = content

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": self._content}}]}

    def fake_post(url, headers=None, json=None, timeout=None):  # noqa: A002
        auth_val = (headers or {}).get("Authorization", "")
        sys_msg = ((json or {}).get("messages") or [{}])[0].get("content", "")
        user_msg = ((json or {}).get("messages") or [{}, {}])[-1].get("content", "")
        remote_calls.append(auth_val)
        if "AI Coach thời gian thực" in sys_msg:
            return FakeResp(
                json_mod.dumps(
                    {"headline": "Đang học", "suggestion": "Giữ nhịp 25p.", "recommended_action": "keep_going"}
                )
            )
        if "Cố vấn Hiệu suất Cá nhân" in sys_msg:
            return FakeResp("1. Duy trì nhịp tập trung tốt. Correlation != Causation.")
        if "kiểm duyệt đường link YouTube" in user_msg:
            return FakeResp(
                json_mod.dumps(
                    {
                        "category": "Education",
                        "productivity_level": 2,
                        "confidence": 0.93,
                        "reason": "Video bài giảng học thuật.",
                    }
                )
            )
        return FakeResp(
            json_mod.dumps(
                {
                    "category": "Productivity",
                    "productivity_level": 1,
                    "confidence": 0.85,
                    "reason": "Phân loại kiểm thử.",
                }
            )
        )

    monkeypatch.setattr(req_mod, "post", fake_post)

    # 1. Exhaust live_nudge (1/1)
    r_nudge = client.post("/api/v1/ai/refresh-live-suggestion", headers=hdr, json={"goal_hours": 4.0}).json()
    assert r_nudge["quota_exceeded"] is False
    assert r_nudge["ai_quota"]["remaining"] == 0
    assert len(remote_calls) == 1

    # 2. Exhaust heartbeat_classify (1/1) with idle_seconds>=120 so live_nudge bg thread does not fire
    t0 = datetime(2026, 12, 20, 3, 0, 0, tzinfo=timezone.utc)
    hb1 = client.post(
        "/api/v1/live/heartbeat",
        headers=hdr,
        json={
            "source": "macos_native_app",
            "app_name": "MysteryToolX",
            "domain": "mystery-portal-one.example",
            "window_title": "Project ZYX Overview",
            "idle_seconds": 180.0,
            "timestamp": t0.isoformat(),
        },
    )
    assert hb1.status_code == 200
    assert len(remote_calls) == 2
    assert repo.get_ai_quota_status(uid, feature="heartbeat_classify")["remaining"] == 0

    # 2nd uncached heartbeat must NOT call OpenAI remotely
    hb2 = client.post(
        "/api/v1/live/heartbeat",
        headers=hdr,
        json={
            "source": "macos_native_app",
            "app_name": "MysteryToolY",
            "domain": "mystery-portal-two.example",
            "window_title": "Project ABC Notes",
            "idle_seconds": 180.0,
            "timestamp": (t0 + timedelta(seconds=5)).isoformat(),
        },
    )
    assert hb2.status_code == 200
    assert len(remote_calls) == 2

    # 3. Exhausting live_nudge & heartbeat_classify must NOT block insights
    ins_payload = {
        "study_hours": 3.2,
        "study_goal_hours": 4.0,
        "avg_session_min": 42.0,
        "social_media_hours": 0.4,
        "tab_switches": 12,
        "productivity_pulse": 82.0,
        "sessions": [{"app": "VS Code", "minutes": 90}],
    }
    ins1 = client.post("/api/v1/ai/insights", headers=hdr, json=ins_payload).json()
    assert ins1["quota_exceeded"] is False
    assert ins1["insight"]["provider"] == "openai"
    assert ins1["ai_quota"]["feature"] == "insights"
    assert ins1["ai_quota"]["used_today"] == 1
    assert ins1["ai_quota"]["remaining"] == 1
    assert len(remote_calls) == 3

    # SHA-256 cache hit on identical insights payload must NOT deduct quota
    ins_cached = client.post("/api/v1/ai/insights", headers=hdr, json=ins_payload).json()
    assert ins_cached["ai_quota"]["used_today"] == 1
    assert len(remote_calls) == 3

    # 4. Exhausting live_nudge & heartbeat_classify must NOT block youtube_classify
    yt_payload = {
        "url": "https://www.youtube.com/watch?v=QUOTAISO123",
        "window_title": "Session 04 Overview",
        "prefer_ai": True,
    }
    yt1 = client.post("/api/v1/ai/classify-youtube", headers=hdr, json=yt_payload).json()
    assert yt1["quota_exceeded"] is False
    assert yt1["ai_quota"]["feature"] == "youtube_classify"
    assert yt1["ai_quota"]["used_today"] == 1
    assert yt1["ai_quota"]["remaining"] == 1
    assert len(remote_calls) == 4

    # Cache hit on same video must NOT deduct youtube_classify
    yt_cached = client.post("/api/v1/ai/classify-youtube", headers=hdr, json=yt_payload).json()
    assert yt_cached["ai_quota"]["used_today"] == 1
    assert len(remote_calls) == 4

    # Custom user key on /ai/insights and /ai/classify-youtube must NOT deduct any bucket
    ins_custom = client.post(
        "/api/v1/ai/insights",
        headers={**hdr, "X-OpenAI-Api-Key": "sk-custom-insights"},
        json={**ins_payload, "study_hours": 3.8},
    ).json()
    assert ins_custom["quota_exceeded"] is False
    assert ins_custom["ai_quota"]["buckets"]["insights"]["used_today"] == 1
    assert remote_calls[-1] == "Bearer sk-custom-insights"

    yt_custom = client.post(
        "/api/v1/ai/classify-youtube",
        headers={**hdr, "X-OpenAI-Api-Key": "sk-custom-yt"},
        json={"url": "https://www.youtube.com/watch?v=CUSTOMKEY99", "window_title": "Session 09", "prefer_ai": True},
    ).json()
    assert yt_custom["quota_exceeded"] is False
    assert yt_custom["ai_quota"]["buckets"]["youtube_classify"]["used_today"] == 1
    assert remote_calls[-1] == "Bearer sk-custom-yt"

    # Stored shape uses {"date": ..., "buckets": {...}}
    stored = repo.ai_quota_by_user[uid]
    assert set(stored.keys()) == {"date", "buckets"}
    assert stored["buckets"] == {
        "live_nudge": 1,
        "heartbeat_classify": 1,
        "insights": 1,
        "youtube_classify": 1,
    }


def test_ai_quota_legacy_migration_custom_key_and_rollover(monkeypatch) -> None:
    import backend.app.main as main_mod

    repo.reset()
    for var in (
        "OPENAI_DAILY_LIMIT_PER_USER",
        "OPENAI_DAILY_LIMIT_LIVE_NUDGE",
        "OPENAI_DAILY_LIMIT_HEARTBEAT_CLASSIFY",
        "OPENAI_DAILY_LIMIT_INSIGHTS",
        "OPENAI_DAILY_LIMIT_YOUTUBE_CLASSIFY",
    ):
        monkeypatch.delenv(var, raising=False)

    tz = main_mod.DEFAULT_TZ
    uid = "legacy_rollover_user"
    today_dt = datetime(2026, 12, 20, 23, 50, 0, tzinfo=tz)
    next_day_dt = datetime(2026, 12, 21, 0, 5, 0, tzinfo=tz)

    class FakeDateTime(datetime):
        current = today_dt

        @classmethod
        def now(cls, tz=None):  # noqa: A002
            if tz is None:
                return cls.current
            return cls.current.astimezone(tz)

    monkeypatch.setattr(main_mod, "datetime", FakeDateTime)

    # Legacy {"date": today, "used": 7} migrates cleanly to live_nudge without crashing
    repo.apply_user_state_dict(uid, {"ai_quota": {"date": "2026-12-20", "used": 7}})
    status = repo.get_ai_quota_status(uid, feature="live_nudge")
    assert status["used_today"] == 7
    assert status["remaining"] == 33
    assert status["buckets"]["heartbeat_classify"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}
    assert status["buckets"]["insights"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}
    assert status["buckets"]["youtube_classify"] == {"daily_limit": 100, "used_today": 0, "remaining": 100}

    # custom_key_supplied=True never deducts any bucket and always returns True
    assert repo.can_use_server_openai(uid, feature="live_nudge", custom_key_supplied=True) is True
    after_custom = repo.record_server_openai_call(uid, feature="insights", custom_key_supplied=True)
    assert after_custom["buckets"]["live_nudge"]["used_today"] == 7
    assert after_custom["buckets"]["insights"]["used_today"] == 0
    # Legacy record was not silently clobbered by custom-key call
    assert repo.ai_quota_by_user[uid] == {"date": "2026-12-20", "used": 7}

    # Recording a real server call in insights normalizes storage while preserving legacy live_nudge count
    after_ins = repo.record_server_openai_call(uid, feature="insights")
    assert after_ins["buckets"]["live_nudge"]["used_today"] == 7
    assert after_ins["buckets"]["insights"]["used_today"] == 1
    assert repo.ai_quota_by_user[uid] == {
        "date": "2026-12-20",
        "buckets": {
            "live_nudge": 7,
            "heartbeat_classify": 0,
            "insights": 1,
            "youtube_classify": 0,
        },
    }

    # Max out all 4 buckets and verify Asia/Ho_Chi_Minh date rollover resets all 4
    repo.ai_quota_by_user[uid] = {
        "date": "2026-12-20",
        "buckets": {
            "live_nudge": 40,
            "heartbeat_classify": 100,
            "insights": 100,
            "youtube_classify": 100,
        },
    }
    assert repo.can_use_server_openai(uid, feature="live_nudge") is False
    assert repo.can_use_server_openai(uid, feature="live_nudge", custom_key_supplied=True) is True
    assert repo.can_use_server_openai(uid, feature="heartbeat_classify") is False
    assert repo.can_use_server_openai(uid, feature="insights") is False
    assert repo.can_use_server_openai(uid, feature="youtube_classify") is False

    FakeDateTime.current = next_day_dt
    rolled = repo.get_ai_quota_status(uid, feature="live_nudge")
    assert rolled["date"] == "2026-12-21"
    assert rolled["buckets"] == {
        "live_nudge": {"daily_limit": 40, "used_today": 0, "remaining": 40},
        "heartbeat_classify": {"daily_limit": 100, "used_today": 0, "remaining": 100},
        "insights": {"daily_limit": 100, "used_today": 0, "remaining": 100},
        "youtube_classify": {"daily_limit": 100, "used_today": 0, "remaining": 100},
    }
    after_rollover_call = repo.record_server_openai_call(uid, feature="youtube_classify")
    assert after_rollover_call["buckets"]["youtube_classify"]["used_today"] == 1
    assert repo.ai_quota_by_user[uid] == {
        "date": "2026-12-21",
        "buckets": {
            "live_nudge": 0,
            "heartbeat_classify": 0,
            "insights": 0,
            "youtube_classify": 1,
        },
    }
