-- =============================================================================
-- LifeAnalytics – Personal Data Intelligence Platform
-- Domain 3: Production PostgreSQL 16 Schema (OLTP + Gold Serving Layer)
-- =============================================================================
-- STRICT DATA POLICY:
--   1. Zero fake user profiles, emails, phone numbers, or fabricated events.
--   2. Only non-personal system reference rows in `activity_categories` are seeded.
--   3. All timestamps use TIMESTAMPTZ (UTC storage, client/user timezone projection).
--   4. Multi-device offline-first sync enforced via UNIQUE `idempotency_key`.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- -----------------------------------------------------------------------------
-- 1. users: Privacy-first user root entity (supports local-first & opt-in sync)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_subject_id     VARCHAR(128) UNIQUE,
    timezone                VARCHAR(64) NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    locale                  VARCHAR(16) NOT NULL DEFAULT 'vi-VN',
    privacy_sync_enabled    BOOLEAN NOT NULL DEFAULT FALSE,
    tracking_paused_until   TIMESTAMPTZ,
    excluded_apps           JSONB NOT NULL DEFAULT '[]'::jsonb,
    consent_version         VARCHAR(32),
    consented_at            TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ
);

-- -----------------------------------------------------------------------------
-- 2. devices: Registered client collectors per user (MacBook, Android, Browser)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS devices (
    device_id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    device_fingerprint_hash VARCHAR(128) NOT NULL,
    device_name             VARCHAR(100) NOT NULL,
    platform                VARCHAR(32) NOT NULL CHECK (
        platform IN ('macos', 'windows', 'linux', 'android', 'ios', 'browser', 'vscode')
    ),
    collector_type          VARCHAR(64) NOT NULL CHECK (
        collector_type IN (
            'activitywatch',
            'android_usagestats',
            'browser_extension',
            'vscode_extension',
            'calendar_sync',
            'health_connect',
            'manual'
        )
    ),
    collector_version       VARCHAR(32),
    os_version              VARCHAR(64),
    device_token_hash       VARCHAR(128) UNIQUE,
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    last_sync_cursor        TIMESTAMPTZ,
    last_seen_at            TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_devices_user_fingerprint UNIQUE (user_id, device_fingerprint_hash)
);

CREATE INDEX IF NOT EXISTS idx_devices_user_active
    ON devices (user_id, is_active);

-- -----------------------------------------------------------------------------
-- 3. activity_categories: System reference lookup taxonomy (seeded below)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_categories (
    category_id             SMALLSERIAL PRIMARY KEY,
    slug                    VARCHAR(50) NOT NULL UNIQUE,
    display_name            VARCHAR(100) NOT NULL UNIQUE,
    display_name_vi         VARCHAR(100) NOT NULL,
    productivity_weight     NUMERIC(4, 2) NOT NULL DEFAULT 0.00 CHECK (
        productivity_weight >= -1.00 AND productivity_weight <= 1.00
    ),
    is_productive           BOOLEAN NOT NULL DEFAULT FALSE,
    is_distraction          BOOLEAN NOT NULL DEFAULT FALSE,
    color_hex               CHAR(7) NOT NULL DEFAULT '#64748B' CHECK (
        color_hex ~ '^#[0-9A-Fa-f]{6}$'
    ),
    is_system               BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 4. raw_events: Idempotent sanitized ingestion landing table (Bronze/OLTP)
--    Note: At >10M rows/month, migrate to monthly declarative RANGE partitions
--    on `start_time` via pg_partman (documented in Architecture Section 3.1).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS raw_events (
    raw_event_id            BIGSERIAL PRIMARY KEY,
    user_id                 UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    device_id               UUID NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    idempotency_key         VARCHAR(128) NOT NULL UNIQUE,
    source                  VARCHAR(64) NOT NULL,
    start_time              TIMESTAMPTZ NOT NULL,
    end_time                TIMESTAMPTZ NOT NULL,
    duration_sec            DOUBLE PRECISION NOT NULL,
    app_name                VARCHAR(255) NOT NULL,
    sanitized_title         TEXT,
    sanitized_url           TEXT,
    domain                  VARCHAR(255),
    is_afk                  BOOLEAN NOT NULL DEFAULT FALSE,
    privacy_scrubbed        BOOLEAN NOT NULL DEFAULT TRUE CHECK (privacy_scrubbed = TRUE),
    payload_metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    processed_status        VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (
        processed_status IN ('pending', 'processed', 'skipped_excluded', 'failed')
    ),
    ingested_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_raw_events_time_order CHECK (end_time >= start_time),
    CONSTRAINT chk_raw_events_duration_nonneg CHECK (duration_sec >= 0)
);

CREATE INDEX IF NOT EXISTS idx_raw_events_user_start_desc
    ON raw_events (user_id, start_time DESC);

CREATE INDEX IF NOT EXISTS idx_raw_events_device_start_desc
    ON raw_events (device_id, start_time DESC);

CREATE INDEX IF NOT EXISTS idx_raw_events_pending
    ON raw_events (processed_status, ingested_at)
    WHERE processed_status = 'pending';

-- -----------------------------------------------------------------------------
-- 5. focus_sessions: Continuous deep-work/study intervals post-sessionization
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS focus_sessions (
    session_id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    primary_device_id           UUID REFERENCES devices(device_id) ON DELETE SET NULL,
    primary_category_id         SMALLINT NOT NULL REFERENCES activity_categories(category_id),
    idempotency_key             VARCHAR(128) NOT NULL UNIQUE,
    start_time                  TIMESTAMPTZ NOT NULL,
    end_time                    TIMESTAMPTZ NOT NULL,
    duration_sec                DOUBLE PRECISION NOT NULL,
    interruption_count          INTEGER NOT NULL DEFAULT 0 CHECK (interruption_count >= 0),
    multitasking_overlap_sec    DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (multitasking_overlap_sec >= 0),
    deep_focus_qualified        BOOLEAN NOT NULL DEFAULT FALSE,
    session_quality_score       NUMERIC(5, 2) CHECK (
        session_quality_score IS NULL OR (session_quality_score >= 0 AND session_quality_score <= 100)
    ),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_focus_sessions_time_order CHECK (end_time >= start_time),
    CONSTRAINT chk_focus_sessions_duration_nonneg CHECK (duration_sec >= 0)
);

CREATE INDEX IF NOT EXISTS idx_focus_sessions_user_start_desc
    ON focus_sessions (user_id, start_time DESC);

-- -----------------------------------------------------------------------------
-- 6. activity_events: Silver normalized, AFK-cleaned, cross-device fused events
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_events (
    activity_event_id           BIGSERIAL PRIMARY KEY,
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    device_id                   UUID REFERENCES devices(device_id) ON DELETE SET NULL,
    raw_event_id                BIGINT REFERENCES raw_events(raw_event_id) ON DELETE SET NULL,
    session_id                  UUID REFERENCES focus_sessions(session_id) ON DELETE SET NULL,
    idempotency_key             VARCHAR(128) NOT NULL UNIQUE,
    start_time                  TIMESTAMPTZ NOT NULL,
    end_time                    TIMESTAMPTZ NOT NULL,
    duration_sec                DOUBLE PRECISION NOT NULL,
    effective_duration_sec      DOUBLE PRECISION NOT NULL DEFAULT 0,
    app_name                    VARCHAR(255) NOT NULL,
    sanitized_title             TEXT,
    domain                      VARCHAR(255),
    category_id                 SMALLINT NOT NULL REFERENCES activity_categories(category_id),
    classification_tier         SMALLINT NOT NULL DEFAULT 1 CHECK (
        classification_tier IN (0, 1, 2, 3)
    ),
    classification_confidence   NUMERIC(5, 4) NOT NULL DEFAULT 1.0000 CHECK (
        classification_confidence >= 0 AND classification_confidence <= 1
    ),
    is_passive_learning         BOOLEAN NOT NULL DEFAULT FALSE,
    is_multitasking_overlap     BOOLEAN NOT NULL DEFAULT FALSE,
    overlap_with_device_id      UUID REFERENCES devices(device_id) ON DELETE SET NULL,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_activity_events_time_order CHECK (end_time >= start_time),
    CONSTRAINT chk_activity_events_duration_nonneg CHECK (
        duration_sec >= 0
        AND effective_duration_sec >= 0
        AND effective_duration_sec <= duration_sec
    )
);

CREATE INDEX IF NOT EXISTS idx_activity_events_user_start_desc
    ON activity_events (user_id, start_time DESC);

CREATE INDEX IF NOT EXISTS idx_activity_events_user_category_start
    ON activity_events (user_id, category_id, start_time DESC);

-- -----------------------------------------------------------------------------
-- 7. classification_feedback: Active-learning user overrides (CDC via Debezium)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS classification_feedback (
    feedback_id                 BIGSERIAL PRIMARY KEY,
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    activity_event_id           BIGINT REFERENCES activity_events(activity_event_id) ON DELETE SET NULL,
    idempotency_key             VARCHAR(128) NOT NULL UNIQUE,
    app_name                    VARCHAR(255) NOT NULL,
    domain                      VARCHAR(255),
    title_pattern               VARCHAR(500),
    previous_category_id        SMALLINT REFERENCES activity_categories(category_id),
    corrected_category_id       SMALLINT NOT NULL REFERENCES activity_categories(category_id),
    apply_as_permanent_rule     BOOLEAN NOT NULL DEFAULT FALSE,
    used_in_model_version       VARCHAR(64),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_classification_feedback_user_created
    ON classification_feedback (user_id, created_at DESC);

-- -----------------------------------------------------------------------------
-- 8. daily_metrics: Gold Layer pre-aggregated daily KPIs & Focus Score (0-100)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_metrics (
    daily_metric_id             BIGSERIAL PRIMARY KEY,
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    metric_date                 DATE NOT NULL,
    timezone                    VARCHAR(64) NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
    total_active_sec            DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (
        total_active_sec >= 0 AND total_active_sec <= 86400
    ),
    education_sec               DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (education_sec >= 0),
    coding_sec                  DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (coding_sec >= 0),
    productivity_sec            DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (productivity_sec >= 0),
    social_media_sec            DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (social_media_sec >= 0),
    entertainment_sec           DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (entertainment_sec >= 0),
    personal_sec                DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (personal_sec >= 0),
    other_sec                   DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (other_sec >= 0),
    desktop_active_sec          DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (desktop_active_sec >= 0),
    mobile_active_sec           DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (mobile_active_sec >= 0),
    multitasking_overlap_sec    DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (multitasking_overlap_sec >= 0),
    focus_session_count         INTEGER NOT NULL DEFAULT 0 CHECK (focus_session_count >= 0),
    avg_focus_session_sec       DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (avg_focus_session_sec >= 0),
    longest_focus_session_sec   DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (longest_focus_session_sec >= 0),
    context_switch_count        INTEGER NOT NULL DEFAULT 0 CHECK (context_switch_count >= 0),
    peak_study_hour             SMALLINT CHECK (
        peak_study_hour IS NULL OR (peak_study_hour >= 0 AND peak_study_hour <= 23)
    ),
    goal_completion_ratio       NUMERIC(5, 4) NOT NULL DEFAULT 0 CHECK (goal_completion_ratio >= 0),
    focus_score                 NUMERIC(5, 2) NOT NULL DEFAULT 0 CHECK (
        focus_score >= 0 AND focus_score <= 100
    ),
    focus_band                  VARCHAR(32) CHECK (
        focus_band IS NULL OR focus_band IN ('Xuất sắc', 'Khá tốt', 'Trung bình', 'Cần cải thiện')
    ),
    day_archetype               VARCHAR(64),
    is_anomaly                  BOOLEAN NOT NULL DEFAULT FALSE,
    computed_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_daily_metrics_user_date UNIQUE (user_id, metric_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_metrics_user_date_desc
    ON daily_metrics (user_id, metric_date DESC);

-- -----------------------------------------------------------------------------
-- 9. weekly_metrics: Gold Layer ISO-week behavioral summaries & 7x24 heatmaps
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS weekly_metrics (
    weekly_metric_id            BIGSERIAL PRIMARY KEY,
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    week_start_date             DATE NOT NULL,
    week_end_date               DATE NOT NULL,
    total_active_sec            DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (total_active_sec >= 0),
    productive_sec              DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (productive_sec >= 0),
    distraction_sec             DOUBLE PRECISION NOT NULL DEFAULT 0 CHECK (distraction_sec >= 0),
    avg_daily_focus_score       NUMERIC(5, 2) NOT NULL DEFAULT 0 CHECK (
        avg_daily_focus_score >= 0 AND avg_daily_focus_score <= 100
    ),
    study_trend_slope           NUMERIC(8, 4),
    consistency_score           NUMERIC(5, 2) CHECK (
        consistency_score IS NULL OR (consistency_score >= 0 AND consistency_score <= 100)
    ),
    goals_met_days              SMALLINT NOT NULL DEFAULT 0 CHECK (
        goals_met_days >= 0 AND goals_met_days <= 7
    ),
    top_productive_apps         JSONB NOT NULL DEFAULT '[]'::jsonb,
    top_distraction_apps        JSONB NOT NULL DEFAULT '[]'::jsonb,
    heatmap_7x24                JSONB NOT NULL DEFAULT '{}'::jsonb,
    computed_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_weekly_metrics_date_order CHECK (week_end_date >= week_start_date),
    CONSTRAINT uq_weekly_metrics_user_week UNIQUE (user_id, week_start_date)
);

CREATE INDEX IF NOT EXISTS idx_weekly_metrics_user_week_desc
    ON weekly_metrics (user_id, week_start_date DESC);

-- -----------------------------------------------------------------------------
-- 10. user_goals: Explicit study/work/screen-time goals (CDC via Debezium)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_goals (
    goal_id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    category_id                 SMALLINT REFERENCES activity_categories(category_id),
    goal_type                   VARCHAR(32) NOT NULL CHECK (
        goal_type IN (
            'min_daily_hours',
            'max_daily_hours',
            'min_focus_sessions',
            'target_focus_score',
            'weekly_study_hours'
        )
    ),
    title                       VARCHAR(200) NOT NULL,
    target_value                DOUBLE PRECISION NOT NULL CHECK (target_value >= 0),
    unit                        VARCHAR(24) NOT NULL DEFAULT 'hours' CHECK (
        unit IN ('hours', 'minutes', 'sessions', 'score')
    ),
    start_date                  DATE NOT NULL,
    end_date                    DATE,
    is_active                   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_user_goals_date_order CHECK (end_date IS NULL OR end_date >= start_date)
);

CREATE INDEX IF NOT EXISTS idx_user_goals_user_active
    ON user_goals (user_id, is_active);

-- -----------------------------------------------------------------------------
-- 11. predictions: Time-series & ML forecasts (Prophet, XGBoost, Recommender)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS predictions (
    prediction_id               BIGSERIAL PRIMARY KEY,
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    target_date                 DATE NOT NULL,
    prediction_type             VARCHAR(64) NOT NULL CHECK (
        prediction_type IN (
            'study_hours_forecast',
            'focus_score_forecast',
            'burnout_risk',
            'goal_miss_probability',
            'optimal_study_slot'
        )
    ),
    predicted_value             DOUBLE PRECISION NOT NULL,
    confidence_lower            DOUBLE PRECISION,
    confidence_upper            DOUBLE PRECISION,
    model_name                  VARCHAR(64) NOT NULL,
    model_version               VARCHAR(32) NOT NULL,
    feature_snapshot            JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_predictions_bounds CHECK (
        confidence_lower IS NULL
        OR confidence_upper IS NULL
        OR confidence_upper >= confidence_lower
    ),
    CONSTRAINT uq_predictions_user_target_model UNIQUE (
        user_id, target_date, prediction_type, model_version
    )
);

CREATE INDEX IF NOT EXISTS idx_predictions_user_target_desc
    ON predictions (user_id, target_date DESC);

-- -----------------------------------------------------------------------------
-- 12. insights: Evidence-grounded non-causal behavioral insight cards
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS insights (
    insight_id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    start_time                  TIMESTAMPTZ NOT NULL,
    end_time                    TIMESTAMPTZ NOT NULL,
    insight_category            VARCHAR(64) NOT NULL CHECK (
        insight_category IN (
            'peak_focus',
            'distraction_correlation',
            'habit_streak',
            'anomaly_alert',
            'schedule_recommendation',
            'weekly_digest'
        )
    ),
    severity                    VARCHAR(16) NOT NULL DEFAULT 'info' CHECK (
        severity IN ('info', 'positive', 'warning')
    ),
    title                       VARCHAR(255) NOT NULL,
    summary_text                TEXT NOT NULL,
    statistical_evidence        JSONB NOT NULL DEFAULT '{}'::jsonb,
    non_causal_disclaimer       BOOLEAN NOT NULL DEFAULT TRUE CHECK (non_causal_disclaimer = TRUE),
    is_read                     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_insights_time_order CHECK (end_time >= start_time)
);

CREATE INDEX IF NOT EXISTS idx_insights_user_start_desc
    ON insights (user_id, start_time DESC);

-- =============================================================================
-- REFERENCE LOOKUP SEED DATA ONLY (Non-personal system taxonomy)
-- =============================================================================
INSERT INTO activity_categories (
    slug,
    display_name,
    display_name_vi,
    productivity_weight,
    is_productive,
    is_distraction,
    color_hex,
    is_system
)
VALUES
    ('education',     'Education',     'Học tập & Nghiên cứu',  1.00, TRUE,  FALSE, '#2563EB', TRUE),
    ('coding',        'Coding',        'Lập trình & Kỹ thuật',  1.00, TRUE,  FALSE, '#10B981', TRUE),
    ('productivity',  'Productivity',  'Công việc & Năng suất', 0.85, TRUE,  FALSE, '#0EA5E9', TRUE),
    ('personal',      'Personal',      'Cá nhân & Đời sống',    0.20, FALSE, FALSE, '#8B5CF6', TRUE),
    ('entertainment', 'Entertainment', 'Giải trí',             -0.40, FALSE, TRUE,  '#F59E0B', TRUE),
    ('social_media',  'Social Media',  'Mạng xã hội',          -0.75, FALSE, TRUE,  '#EF4444', TRUE),
    ('other',         'Other',         'Khác / Chưa phân loại', 0.00, FALSE, FALSE, '#64748B', TRUE)
ON CONFLICT (slug) DO NOTHING;
