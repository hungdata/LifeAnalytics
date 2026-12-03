-- =============================================================================
-- LifeAnalytics — 100% Pure-Web Cloud PostgreSQL 16 Schema (12 Core Tables)
-- Compatible with Supabase, Neon Serverless Postgres, Render Postgres & Docker
-- Strict Real-Data Policy: Seeds ONLY reference lookup rows in `activity_categories`.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Users (Web Accounts)
CREATE TABLE IF NOT EXISTS users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email_hash VARCHAR(64) UNIQUE NOT NULL,
    display_name VARCHAR(120),
    timezone VARCHAR(64) NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Web Sessions Auth (Browser JWT / OAuth2 Session Tokens)
CREATE TABLE IF NOT EXISTS web_sessions_auth (
    session_token_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_sha256 VARCHAR(64) UNIQUE NOT NULL,
    user_agent_summary VARCHAR(180),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Activity Categories (Reference Lookup Table)
CREATE TABLE IF NOT EXISTS activity_categories (
    category_id SERIAL PRIMARY KEY,
    name VARCHAR(50) UNIQUE NOT NULL,
    is_productive BOOLEAN NOT NULL DEFAULT FALSE,
    color_hex VARCHAR(7) NOT NULL DEFAULT '#64748B',
    description TEXT
);

-- 4. Raw Events (Bronze Landing Table — Idempotent Web Ingestion)
CREATE TABLE IF NOT EXISTS raw_events (
    raw_event_id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    idempotency_key VARCHAR(128) UNIQUE NOT NULL,
    source VARCHAR(40) NOT NULL CHECK (source IN ('web_focus_room', 'github_web', 'calendar_ics', 'csv_upload', 'manual_web')),
    raw_payload JSONB NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Activity Events (Silver Cleaned & Classified Web Events)
CREATE TABLE IF NOT EXISTS activity_events (
    event_id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    idempotency_key VARCHAR(128) UNIQUE NOT NULL,
    source VARCHAR(40) NOT NULL,
    category_name VARCHAR(50) NOT NULL REFERENCES activity_categories(name),
    title VARCHAR(255) NOT NULL,
    sanitized_url TEXT,
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    duration_sec DOUBLE PRECISION NOT NULL CHECK (duration_sec >= 0),
    hidden_duration_sec DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (hidden_duration_sec >= 0),
    tab_switches INTEGER NOT NULL DEFAULT 0 CHECK (tab_switches >= 0),
    is_multitasking_overlap BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_activity_time_order CHECK (end_time >= start_time)
);

CREATE INDEX IF NOT EXISTS idx_activity_events_user_start
    ON activity_events (user_id, start_time DESC);

-- 6. Classification Feedback (Human-in-the-Loop Category Overrides)
CREATE TABLE IF NOT EXISTS classification_feedback (
    feedback_id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    pattern_text VARCHAR(255) NOT NULL,
    predicted_category VARCHAR(50),
    corrected_category VARCHAR(50) NOT NULL REFERENCES activity_categories(name),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Focus Sessions (Contiguous Deep-Work Blocks on the Web)
CREATE TABLE IF NOT EXISTS focus_sessions (
    focus_session_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    task_title VARCHAR(255) NOT NULL,
    category_name VARCHAR(50) NOT NULL REFERENCES activity_categories(name),
    start_time TIMESTAMPTZ NOT NULL,
    end_time TIMESTAMPTZ NOT NULL,
    active_duration_sec DOUBLE PRECISION NOT NULL CHECK (active_duration_sec >= 0),
    hidden_duration_sec DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (hidden_duration_sec >= 0),
    tab_switches INTEGER NOT NULL DEFAULT 0 CHECK (tab_switches >= 0),
    is_passive_reading BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT chk_focus_session_order CHECK (end_time >= start_time)
);

CREATE INDEX IF NOT EXISTS idx_focus_sessions_user_start
    ON focus_sessions (user_id, start_time DESC);

-- 8. Tab Switch Logs (Browser Page Visibility API Granular Telemetry)
CREATE TABLE IF NOT EXISTS tab_switch_logs (
    switch_id BIGSERIAL PRIMARY KEY,
    focus_session_id UUID REFERENCES focus_sessions(focus_session_id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    switched_out_at TIMESTAMPTZ NOT NULL,
    returned_at TIMESTAMPTZ,
    away_duration_sec DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (away_duration_sec >= 0),
    visibility_state VARCHAR(32) NOT NULL DEFAULT 'hidden'
);

-- 9. Daily Metrics (Gold Layer Daily Summary & Focus Score)
CREATE TABLE IF NOT EXISTS daily_metrics (
    metric_id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    metric_date DATE NOT NULL,
    study_hours DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (study_hours >= 0),
    social_media_hours DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (social_media_hours >= 0),
    avg_focus_session_min DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (avg_focus_session_min >= 0),
    total_tab_switches INTEGER NOT NULL DEFAULT 0 CHECK (total_tab_switches >= 0),
    focus_score DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (focus_score >= 0 AND focus_score <= 100),
    peak_focus_window VARCHAR(32),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, metric_date)
);

-- 10. Weekly Metrics (Gold Layer Weekly Trends & Consistency)
CREATE TABLE IF NOT EXISTS weekly_metrics (
    weekly_id BIGSERIAL PRIMARY KEY,
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    iso_year INTEGER NOT NULL,
    iso_week INTEGER NOT NULL,
    total_study_hours DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (total_study_hours >= 0),
    mean_focus_score DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (mean_focus_score >= 0 AND mean_focus_score <= 100),
    goal_completion_rate DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (goal_completion_rate >= 0 AND goal_completion_rate <= 100),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, iso_year, iso_week)
);

-- 11. User Goals (Daily & Weekly Study Commitments)
CREATE TABLE IF NOT EXISTS user_goals (
    goal_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    target_study_hours DOUBLE PRECISION NOT NULL DEFAULT 4.0 CHECK (target_study_hours > 0),
    is_completed BOOLEAN NOT NULL DEFAULT FALSE,
    target_date DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 12. Insights (OpenAI `gpt-4o-mini` & Statistical Non-Causal Study Coaching)
CREATE TABLE IF NOT EXISTS insights (
    insight_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
    metric_date DATE NOT NULL DEFAULT CURRENT_DATE,
    provider VARCHAR(50) NOT NULL DEFAULT 'openai',
    model_name VARCHAR(64) NOT NULL DEFAULT 'gpt-4o-mini',
    insight_markdown TEXT NOT NULL,
    non_causal_disclaimer VARCHAR(200) NOT NULL DEFAULT 'Correlation != Causation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed ONLY Non-Personal Reference Activity Categories
INSERT INTO activity_categories (name, is_productive, color_hex, description) VALUES
    ('Coding', TRUE, '#2563EB', 'Software engineering, GitHub commits, debugging, SQL & API work'),
    ('Education', TRUE, '#10B981', 'Online courses, lectures, textbooks, academic papers & exam prep'),
    ('Productivity', TRUE, '#06B6D4', 'Planning, documentation, notes, calendar & study organization'),
    ('Social Media', FALSE, '#EF4444', 'Social feeds and short-form distraction tabs'),
    ('Entertainment', FALSE, '#F59E0B', 'Video streaming, music & gaming tabs'),
    ('Personal', FALSE, '#8B5CF6', 'Personal errands, shopping & life administration'),
    ('Other', FALSE, '#64748B', 'Uncategorized web activity')
ON CONFLICT (name) DO NOTHING;
