-- ProcLens AI Relational Database Schema
-- Designed for SQLite locally and clean migration to PostgreSQL in Phase 6.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS processes (
    process_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    description     TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS cases (
    case_id             TEXT PRIMARY KEY,
    process_id          INTEGER NOT NULL REFERENCES processes(process_id) ON DELETE CASCADE,
    loan_type           TEXT NOT NULL,
    loan_amount_eur     REAL NOT NULL CHECK (loan_amount_eur > 0),
    channel             TEXT NOT NULL,
    branch              TEXT NOT NULL,
    customer_segment    TEXT NOT NULL,
    sla_target_hours    REAL NOT NULL CHECK (sla_target_hours > 0),
    status              TEXT NOT NULL CHECK (status IN ('COMPLETED', 'IN_PROGRESS')),
    outcome             TEXT NOT NULL CHECK (outcome IN ('APPROVED', 'REJECTED', 'OPEN')),
    started_at          TEXT NOT NULL,
    completed_at        TEXT,
    cycle_time_hours    REAL,
    sla_breached        INTEGER NOT NULL DEFAULT 0 CHECK (sla_breached IN (0, 1)),
    rework_count        INTEGER NOT NULL DEFAULT 0 CHECK (rework_count >= 0),
    estimated_cost_eur  REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS events (
    event_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id             TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    activity            TEXT NOT NULL,
    department          TEXT NOT NULL,
    resource            TEXT NOT NULL,
    timestamp           TEXT NOT NULL,
    duration_minutes    INTEGER NOT NULL DEFAULT 0,
    event_cost_eur      REAL NOT NULL DEFAULT 0.0,
    is_rework           INTEGER NOT NULL DEFAULT 0 CHECK (is_rework IN (0, 1))
);

-- Indexes to keep analytical SQL queries fast
CREATE INDEX IF NOT EXISTS idx_events_case_ts ON events(case_id, timestamp, event_id);
CREATE INDEX IF NOT EXISTS idx_events_activity ON events(activity);
CREATE INDEX IF NOT EXISTS idx_events_department ON events(department);
CREATE INDEX IF NOT EXISTS idx_cases_loan_type ON cases(loan_type);
CREATE INDEX IF NOT EXISTS idx_cases_channel ON cases(channel);
CREATE INDEX IF NOT EXISTS idx_cases_status ON cases(status);
CREATE INDEX IF NOT EXISTS idx_cases_sla ON cases(sla_breached);

-- Analytical View: Activity-to-Activity Transitions using LEAD() Window Function
-- Computes how many hours each case waits between consecutive process steps.
DROP VIEW IF EXISTS v_activity_transitions;
CREATE VIEW v_activity_transitions AS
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
        (julianday(LEAD(e.timestamp) OVER (PARTITION BY e.case_id ORDER BY e.timestamp, e.event_id))
         - julianday(e.timestamp)) * 24.0,
        2
    ) AS transition_hours
FROM events e
JOIN cases c ON c.case_id = e.case_id;
