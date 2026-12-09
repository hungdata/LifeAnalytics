-- =============================================================================
-- LifeAnalytics — Unified PostgreSQL 16 Schema (Active Multi-User Runtime)
-- Matches `backend/app/persistence.py` (`la_*` per-user isolated tables).
-- =============================================================================

-- 1. Users directory
CREATE TABLE IF NOT EXISTS la_users (
    user_id TEXT PRIMARY KEY,
    email_hash TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Revocable per-user Device Tokens (`la_dev_...`)
CREATE TABLE IF NOT EXISTS la_device_tokens (
    token_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES la_users(user_id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    token_prefix TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT 'macOS / Windows / Browser',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS la_device_tokens_user_idx ON la_device_tokens (user_id);

-- 3. Per-user Hyper Focus state, rules, shifts & OpenAI daily quota
CREATE TABLE IF NOT EXISTS la_user_state (
    user_id TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Per-user telemetry & Focus Room activity events
CREATE TABLE IF NOT EXISTS la_events (
    idempotency_key TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    start_time TEXT NOT NULL,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS la_events_user_start_idx ON la_events (user_id, start_time);

-- 5. Short-lived Google PKCE device pairing sessions
CREATE TABLE IF NOT EXISTS la_pair_sessions (
    pair_code TEXT PRIMARY KEY,
    claim_challenge TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT 'LifeAnalytics Device',
    user_id TEXT NOT NULL DEFAULT '',
    wrapped_token TEXT NOT NULL DEFAULT '',
    user_email TEXT NOT NULL DEFAULT '',
    user_display_name TEXT NOT NULL DEFAULT '',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    approved_at TIMESTAMPTZ,
    claimed_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS la_pair_sessions_exp_idx ON la_pair_sessions (expires_at);

-- 6. Legacy single-tenant snapshot key (kept for backwards-compatible migration)
CREATE TABLE IF NOT EXISTS la_state (
    state_key TEXT PRIMARY KEY,
    payload JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
