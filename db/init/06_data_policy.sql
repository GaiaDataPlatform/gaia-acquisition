-- =============================================================================
-- Migration 003 — Data Policy Manager
-- Summary rules per aggregazione InfluxDB (gaia_live → gaia_summary)
-- Retention policies per bucket
-- =============================================================================

-- Tipo enum per funzioni di aggregazione Flux
DO $$ BEGIN
    CREATE TYPE gaia.agg_function AS ENUM ('mean', 'min', 'max', 'last', 'sum', 'count');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Retention policies per i bucket InfluxDB
-- I valori vengono letti dalla webapp e applicati tramite API InfluxDB
CREATE TABLE IF NOT EXISTS gaia.retention_policies (
    id              SERIAL PRIMARY KEY,
    bucket_name     TEXT NOT NULL UNIQUE,          -- 'gaia_raw', 'gaia_live', 'gaia_summary'
    retention_days  INTEGER,                        -- NULL = infinita
    description     TEXT,
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_by      TEXT DEFAULT 'system'
);

-- Valori di default
INSERT INTO gaia.retention_policies (bucket_name, retention_days, description) VALUES
    ('gaia_raw',     90,   'Dati NMEA grezzi — default 90 giorni'),
    ('gaia_live',    30,   'Campi parsati a frequenza originale — default 30 giorni'),
    ('gaia_summary', NULL, 'Aggregati — conservazione indefinita')
ON CONFLICT (bucket_name) DO NOTHING;

-- Regole di aggregazione: ogni riga definisce un job di downsampling
-- che legge da gaia_live e scrive in gaia_summary
CREATE TABLE IF NOT EXISTS gaia.summary_rules (
    id                  SERIAL PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,          -- slug identificativo
    description         TEXT,

    -- Sorgente (gaia_live)
    source_measurement  TEXT NOT NULL,                 -- es. 'navigation', 'meteo', 'motion'
    source_fields       TEXT[] NOT NULL,               -- es. ARRAY['lat','lon','sog_knots']
    source_filter       TEXT,                          -- Flux filter opzionale, es. 'r.source_id == "seapath"'

    -- Aggregazione
    agg_function        gaia.agg_function NOT NULL DEFAULT 'mean',
    agg_window          TEXT NOT NULL DEFAULT '1m',    -- es. '1m', '5m', '1h', '1d'

    -- Destinazione (gaia_summary)
    dest_measurement    TEXT NOT NULL,                 -- es. 'navigation_1m'

    -- Stato
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    last_run_at         TIMESTAMPTZ,
    last_run_status     TEXT,                          -- 'ok', 'error: ...'
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

-- Regole di default — granularità 1 minuto per navigation, meteo, motion
INSERT INTO gaia.summary_rules
    (name, description, source_measurement, source_fields, agg_function, agg_window, dest_measurement)
VALUES
    ('nav_1m',
     'Posizione e velocità — media 1 minuto',
     'navigation',
     ARRAY['lat','lon','sog_knots','cog_true','heading_true','altitude_m'],
     'mean', '1m', 'navigation_1m'),

    ('meteo_1m',
     'Dati meteo — media 1 minuto',
     'meteo',
     ARRAY['wind_speed_ms','wind_speed_knots','wind_speed_max_ms','wind_dir_true','pressure_hpa','air_temp_c','rel_humidity','solar_radiation_wm2','dew_point_c'],
     'mean', '1m', 'meteo_1m'),

    ('motion_1m',
     'Moto nave — media 1 minuto',
     'motion',
     ARRAY['roll','pitch','heave','heading_true','rate_of_turn'],
     'mean', '1m', 'motion_1m'),

    ('motion_1m_max',
     'Moto nave — massimo 1 minuto (per valutazione operativa)',
     'motion',
     ARRAY['roll','pitch','heave'],
     'max', '1m', 'motion_1m_max')
ON CONFLICT (name) DO NOTHING;

-- Indice per le query frequenti dell'aggregator
CREATE INDEX IF NOT EXISTS idx_summary_rules_active
    ON gaia.summary_rules (is_active, agg_window);
