-- ProcLens AI — Production PostgreSQL 16 Schema
-- Mirrors src/proclens/db/schema.sql using native PostgreSQL types & EPOCH math.

CREATE TABLE IF NOT EXISTS processes (
    process_id      SERIAL PRIMARY KEY,
    name            VARCHAR(120) NOT NULL UNIQUE,
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS cases (
    case_id             VARCHAR(64) PRIMARY KEY,
    process_id          INTEGER NOT NULL REFERENCES processes(process_id) ON DELETE CASCADE,
    loan_type           VARCHAR(40) NOT NULL,
    loan_amount_eur     NUMERIC(12, 2) NOT NULL CHECK (loan_amount_eur > 0),
    channel             VARCHAR(32) NOT NULL,
    branch              VARCHAR(64) NOT NULL,
    customer_segment    VARCHAR(32) NOT NULL,
    sla_target_hours    NUMERIC(8, 2) NOT NULL CHECK (sla_target_hours > 0),
    status              VARCHAR(20) NOT NULL CHECK (status IN ('COMPLETED', 'IN_PROGRESS')),
    outcome             VARCHAR(20) NOT NULL CHECK (outcome IN ('APPROVED', 'REJECTED', 'OPEN')),
    started_at          TIMESTAMPTZ NOT NULL,
    completed_at        TIMESTAMPTZ,
    cycle_time_hours    NUMERIC(10, 2),
    sla_breached        BOOLEAN NOT NULL DEFAULT FALSE,
    rework_count        INTEGER NOT NULL DEFAULT 0 CHECK (rework_count >= 0),
    estimated_cost_eur  NUMERIC(12, 2) NOT NULL DEFAULT 0.00
);

CREATE TABLE IF NOT EXISTS events (
    event_id            BIGSERIAL PRIMARY KEY,
    case_id             VARCHAR(64) NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    activity            VARCHAR(120) NOT NULL,
    department          VARCHAR(80) NOT NULL,
    resource            VARCHAR(80) NOT NULL,
    timestamp           TIMESTAMPTZ NOT NULL,
    duration_minutes    INTEGER NOT NULL DEFAULT 0,
    event_cost_eur      NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    is_rework           BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS ai_audit_logs (
    audit_id                 BIGSERIAL PRIMARY KEY,
    request_id               VARCHAR(64) NOT NULL UNIQUE,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    question                 TEXT NOT NULL,
    detected_language        VARCHAR(8) NOT NULL,
    intent                   VARCHAR(64) NOT NULL,
    provider_used            VARCHAR(64) NOT NULL,
    grounded                 BOOLEAN NOT NULL,
    blocked_security_attempt BOOLEAN NOT NULL DEFAULT FALSE,
    sql_queries_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
    tools_called_json        JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_latency_ms         NUMERIC(10, 2) NOT NULL DEFAULT 0.00
);

CREATE TABLE IF NOT EXISTS users (
    user_id         SERIAL PRIMARY KEY,
    email           VARCHAR(160) NOT NULL UNIQUE,
    full_name       VARCHAR(120) NOT NULL,
    role            VARCHAR(32) NOT NULL CHECK (role IN ('ADMIN', 'RISK_MANAGER', 'BRANCH_ANALYST')),
    allowed_branch  VARCHAR(64),
    password_hash   TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_pg_events_case_ts ON events(case_id, timestamp, event_id);
CREATE INDEX IF NOT EXISTS idx_pg_events_activity ON events(activity);
CREATE INDEX IF NOT EXISTS idx_pg_cases_loan_type ON cases(loan_type);
CREATE INDEX IF NOT EXISTS idx_pg_cases_channel ON cases(channel);
CREATE INDEX IF NOT EXISTS idx_pg_cases_status ON cases(status);
CREATE INDEX IF NOT EXISTS idx_pg_audit_created ON ai_audit_logs(created_at DESC);

CREATE OR REPLACE VIEW v_activity_transitions AS
SELECT
    e.case_id,
    c.loan_type,
    c.loan_amount_eur,
    c.branch,
    c.channel,
    e.activity AS from_activity,
    LEAD(e.activity) OVER (PARTITION BY e.case_id ORDER BY e.timestamp, e.event_id) AS to_activity,
    e.department AS from_department,
    LEAD(e.department) OVER (PARTITION BY e.case_id ORDER BY e.timestamp, e.event_id) AS to_department,
    e.timestamp AS from_timestamp,
    LEAD(e.timestamp) OVER (PARTITION BY e.case_id ORDER BY e.timestamp, e.event_id) AS to_timestamp,
    ROUND(
        EXTRACT(
            EPOCH FROM (
                LEAD(e.timestamp) OVER (PARTITION BY e.case_id ORDER BY e.timestamp, e.event_id)
                - e.timestamp
            )
        ) / 3600.0,
        2
    ) AS transition_hours
FROM events e
JOIN cases c ON c.case_id = e.case_id;
