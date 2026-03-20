-- =============================================================================
-- init_sqlite.sql
-- Gaia Acquisition Platform — SQLite schema
-- Sostituisce l'intera directory db/init/ (PostgreSQL).
-- Applicato all'avvio del container acq-api (idempotente: IF NOT EXISTS).
-- =============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- USERS
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS users (
    id            TEXT    PRIMARY KEY,
    username      TEXT    NOT NULL UNIQUE,
    display_name  TEXT    NOT NULL,
    email         TEXT,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL DEFAULT 'operator'
                          CHECK (role IN ('admin', 'chief_scientist', 'operator')),
    is_active     INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- ---------------------------------------------------------------------------
-- NMEA DATA SOURCES
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS datasources (
    id              TEXT    PRIMARY KEY,
    name            TEXT    NOT NULL UNIQUE,
    description     TEXT,
    protocol        TEXT    NOT NULL DEFAULT 'udp_broadcast'
                            CHECK (protocol IN ('udp_broadcast', 'udp_unicast', 'tcp_client')),
    host            TEXT    NOT NULL,
    port            INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    parser_hint     TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1,
    notes           TEXT,
    runtime_status  TEXT    NOT NULL DEFAULT 'unknown'
                            CHECK (runtime_status IN ('unknown', 'active', 'idle', 'error')),
    last_seen_at    TEXT,
    last_error      TEXT,
    msg_count_total INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- ---------------------------------------------------------------------------
-- LIVE DISPLAY FIELDS
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS live_display_fields (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    position  INTEGER NOT NULL DEFAULT 0,
    channel   TEXT    NOT NULL UNIQUE,
    label     TEXT    NOT NULL
);

-- ---------------------------------------------------------------------------
-- INFLUXDB RETENTION POLICIES
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS retention_policies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    bucket_name     TEXT    NOT NULL UNIQUE,
    retention_days  INTEGER,
    description     TEXT,
    updated_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_by      TEXT    NOT NULL DEFAULT 'system'
);

INSERT OR IGNORE INTO retention_policies (bucket_name, retention_days, description) VALUES
    ('gaia_raw',     90,   'Raw NMEA data — default 90 days'),
    ('gaia_live',    30,   'Parsed fields at original frequency — default 30 days'),
    ('gaia_summary', NULL, 'Aggregated data — kept indefinitely');

-- ---------------------------------------------------------------------------
-- SUMMARY AGGREGATION RULES  (gaia_live → gaia_summary)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS summary_rules (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT    NOT NULL UNIQUE,
    description         TEXT,
    source_measurement  TEXT    NOT NULL,
    source_fields       TEXT    NOT NULL,   -- JSON array: '["lat","lon"]'
    source_filter       TEXT,
    agg_function        TEXT    NOT NULL DEFAULT 'mean'
                                CHECK (agg_function IN ('mean','min','max','last','sum','count')),
    agg_window          TEXT    NOT NULL DEFAULT '1m',
    dest_measurement    TEXT    NOT NULL,
    is_active           INTEGER NOT NULL DEFAULT 1,
    last_run_at         TEXT,
    last_run_status     TEXT,
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_summary_rules_active
    ON summary_rules (is_active, agg_window);

INSERT OR IGNORE INTO summary_rules
    (name, description, source_measurement, source_fields, agg_function, agg_window, dest_measurement)
VALUES
    ('nav_1m',
     'Position and speed — 1-minute mean',
     'navigation',
     '["lat","lon","sog_knots","cog_true","heading_true","altitude_m"]',
     'mean', '1m', 'navigation_1m'),

    ('meteo_1m',
     'Weather data — 1-minute mean',
     'meteo',
     '["wind_speed_ms","wind_speed_knots","wind_speed_max_ms","wind_dir_true","pressure_hpa","air_temp_c","rel_humidity","solar_radiation_wm2","dew_point_c"]',
     'mean', '1m', 'meteo_1m'),

    ('motion_1m',
     'Vessel motion — 1-minute mean',
     'motion',
     '["roll","pitch","heave","heading_true","rate_of_turn"]',
     'mean', '1m', 'motion_1m'),

    ('motion_1m_max',
     'Vessel motion — 1-minute max (operational assessment)',
     'motion',
     '["roll","pitch","heave"]',
     'max', '1m', 'motion_1m_max');
