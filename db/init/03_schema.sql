-- =============================================================================
-- 03_schema.sql
-- Schema principale della Gaia Data Platform
-- =============================================================================

SET search_path TO gaia, public;

-- ---------------------------------------------------------------------------
-- UTENTI E RUOLI
-- ---------------------------------------------------------------------------

CREATE TYPE gaia.user_role AS ENUM ('admin', 'capo_missione', 'operatore');

CREATE TABLE gaia.users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    username        VARCHAR(64) NOT NULL UNIQUE,
    display_name    VARCHAR(128) NOT NULL,
    email           VARCHAR(256),
    password_hash   TEXT NOT NULL,           -- bcrypt hash
    role            gaia.user_role NOT NULL DEFAULT 'operatore',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.users IS 'Utenti della piattaforma con ruolo (admin, capo_missione, operatore)';

-- ---------------------------------------------------------------------------
-- SORGENTI DATI (datasources per l''ingestor)
-- ---------------------------------------------------------------------------

CREATE TYPE gaia.source_protocol AS ENUM ('udp_broadcast', 'udp_unicast', 'tcp_client');
CREATE TYPE gaia.source_status   AS ENUM ('unknown', 'active', 'idle', 'error');

CREATE TABLE gaia.datasources (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name            VARCHAR(128) NOT NULL UNIQUE,   -- es. 'seapath-main'
    description     TEXT,
    protocol        gaia.source_protocol NOT NULL DEFAULT 'udp_broadcast',
    host            INET NOT NULL,                  -- IP sorgente
    port            INTEGER NOT NULL CHECK (port BETWEEN 1 AND 65535),
    parser_hint     VARCHAR(64),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    notes           TEXT,
    -- Runtime status aggiornato dall'ingestor
    runtime_status  gaia.source_status NOT NULL DEFAULT 'unknown',
    last_seen_at    TIMESTAMPTZ,
    last_error      TEXT,
    msg_count_total BIGINT NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.datasources IS 'Sorgenti NMEA configurate per l''ingestor. Gestite via web-app.';
COMMENT ON COLUMN gaia.datasources.parser_hint IS 'Nome classe parser da forzare. NULL = auto-detect dal sentence_id.';

-- ---------------------------------------------------------------------------
-- CAMPAGNE
-- ---------------------------------------------------------------------------

CREATE TYPE gaia.campaign_status AS ENUM ('pianificata', 'attiva', 'chiusa');

CREATE TABLE gaia.campaigns (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code            VARCHAR(32) NOT NULL UNIQUE,    -- es. 'GAB2026-001'
    name            VARCHAR(256) NOT NULL,
    status          gaia.campaign_status NOT NULL DEFAULT 'pianificata',
    -- Responsabile
    chief_scientist VARCHAR(128),
    institution     VARCHAR(256),
    -- Navigazione
    port_departure  VARCHAR(128),
    port_arrival    VARCHAR(128),
    -- Date (popolate dall'operatore; date_start_actual da timestamp primo evento)
    date_start_planned   DATE,
    date_end_planned     DATE,
    date_start_actual    TIMESTAMPTZ,   -- impostato all'apertura campagna
    date_end_actual      TIMESTAMPTZ,   -- impostato alla chiusura campagna
    -- Metadati
    description     TEXT,
    notes           TEXT,
    created_by      UUID REFERENCES gaia.users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.campaigns IS 'Campagne oceanografiche. Una sola campagna può essere in stato ''attiva'' alla volta.';
COMMENT ON COLUMN gaia.campaigns.code IS 'Codice univoco campagna (es. GAB2026-001). Usato come prefisso per i numeri progressivi delle attività.';

-- Vincolo: una sola campagna attiva alla volta
CREATE UNIQUE INDEX campaigns_one_active_idx
    ON gaia.campaigns (status)
    WHERE status = 'attiva';

-- ---------------------------------------------------------------------------
-- TIPOLOGIE DI ATTIVITÀ
-- ---------------------------------------------------------------------------

CREATE TABLE gaia.activity_types (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name            VARCHAR(128) NOT NULL UNIQUE,   -- es. 'CTD', 'Box-Corer', 'Transetto MB'
    description     TEXT,
    color           CHAR(7) NOT NULL DEFAULT '#3B82F6',  -- hex color per UI
    icon            VARCHAR(64),                         -- nome icona (futuro)
    -- Flag: l'attività ha una geometria lineare (transetto) o puntuale (stazione)?
    is_transect     BOOLEAN NOT NULL DEFAULT FALSE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.activity_types IS 'Tipologie di attività scientifiche configurabili via web-app (CTD, Box-Corer, Transetto MB, Ferrybox, ...).';
COMMENT ON COLUMN gaia.activity_types.is_transect IS 'TRUE = geometria lineare (start + end). FALSE = geometria puntuale (stazione).';

-- ---------------------------------------------------------------------------
-- EVENT TEMPLATES (eventi previsti per ogni tipologia)
-- ---------------------------------------------------------------------------

CREATE TABLE gaia.event_templates (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    activity_type_id UUID NOT NULL REFERENCES gaia.activity_types(id) ON DELETE CASCADE,
    event_name      VARCHAR(128) NOT NULL,   -- es. 'inizio_cast', 'max_depth', 'fine_cast'
    label           VARCHAR(128) NOT NULL,   -- label UI es. 'Inizio Cast'
    description     TEXT,
    sort_order      INTEGER NOT NULL DEFAULT 0,    -- ordine temporale atteso
    is_required     BOOLEAN NOT NULL DEFAULT TRUE,
    -- Alcuni eventi richiedono un valore numerico (es. max_depth in metri)
    has_numeric_value   BOOLEAN NOT NULL DEFAULT FALSE,
    numeric_label       VARCHAR(64),               -- es. 'Profondità (m)'
    numeric_unit        VARCHAR(32),               -- es. 'm', 'nodi', '°C'
    UNIQUE (activity_type_id, event_name)
);

COMMENT ON TABLE gaia.event_templates IS 'Template degli eventi per ogni tipologia di attività. Definisce la sequenza attesa di eventi.';

-- ---------------------------------------------------------------------------
-- ATTIVITÀ (istanze durante una campagna)
-- ---------------------------------------------------------------------------

CREATE TYPE gaia.activity_status AS ENUM ('aperta', 'chiusa');

CREATE TABLE gaia.activities (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    campaign_id     UUID NOT NULL REFERENCES gaia.campaigns(id),
    activity_type_id UUID NOT NULL REFERENCES gaia.activity_types(id),
    status          gaia.activity_status NOT NULL DEFAULT 'aperta',
    -- Numerazione progressiva per campagna e tipo (es. CTD-007)
    -- Calcolato dal trigger al momento dell'inserimento
    sequential_number INTEGER NOT NULL,
    -- Label e note operative
    label           VARCHAR(128),   -- es. 'St. 007', 'CTD-profondo-A'
    notes           TEXT,
    -- Geometria: punto per stazioni, linea per transetti
    -- Popolata automaticamente dal primo/ultimo evento con GPS
    geom            GEOMETRY(GEOMETRY, 4326),
    -- Timestamp di apertura e chiusura (dal primo/ultimo evento)
    opened_at       TIMESTAMPTZ,
    closed_at       TIMESTAMPTZ,
    -- Audit
    created_by      UUID REFERENCES gaia.users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (campaign_id, activity_type_id, sequential_number)
);

COMMENT ON TABLE gaia.activities IS 'Istanze di attività scientifiche durante una campagna. Le attività sono indipendenti e possono essere parallele.';
COMMENT ON COLUMN gaia.activities.geom IS 'Geometria calcolata: POINT per stazioni (posizione primo evento), LINESTRING per transetti (primo e ultimo evento con GPS).';

-- Indice spaziale
CREATE INDEX activities_geom_idx ON gaia.activities USING GIST (geom);

-- ---------------------------------------------------------------------------
-- EVENTI (singola registrazione durante un''attività)
-- ---------------------------------------------------------------------------

CREATE TABLE gaia.events (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    activity_id     UUID NOT NULL REFERENCES gaia.activities(id) ON DELETE CASCADE,
    event_template_id UUID REFERENCES gaia.event_templates(id),
    event_name      VARCHAR(128) NOT NULL,   -- copia da template o libero
    label           VARCHAR(128),
    -- Timestamp dell'evento (UTC — impostato al momento della registrazione)
    event_time      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Valore numerico opzionale (es. profondità massima)
    numeric_value   NUMERIC(12, 4),
    -- Note operatore
    notes           TEXT,
    -- Audit
    recorded_by     UUID REFERENCES gaia.users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.events IS 'Singoli eventi registrati durante un''attività (es. inizio_cast, max_depth, fine_cast).';

-- ---------------------------------------------------------------------------
-- SNAPSHOT STRUMENTALI
-- Valori letti da InfluxDB al momento di ogni evento
-- Struttura JSONB per massima flessibilità (aggiunta nuovi sensori = no migration)
-- ---------------------------------------------------------------------------

CREATE TABLE gaia.event_snapshots (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    event_id        UUID NOT NULL UNIQUE REFERENCES gaia.events(id) ON DELETE CASCADE,
    -- Posizione GPS al momento dell'evento (estratta dal JSON per uso spaziale)
    position        GEOMETRY(POINT, 4326),
    -- Tutti i valori strumentali disponibili in quel momento
    -- Struttura tipica:
    -- {
    --   "navigation": {"lat": 43.1234, "lon": 13.5678, "sog_knots": 0.2, "heading_true": 125.3},
    --   "motion":     {"roll": 1.2, "pitch": 0.8, "heave": 0.3},
    --   "meteo":      {"wind_speed": 12.3, "wind_angle": 270, "air_temp": 18.5, "pressure": 1013.2}
    -- }
    data            JSONB NOT NULL DEFAULT '{}',
    captured_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE gaia.event_snapshots IS 'Snapshot JSONB dei valori strumentali (da InfluxDB) al momento di ogni evento. La struttura JSONB permette aggiunta di nuovi sensori senza migrazioni.';

-- Indice spaziale sulla posizione
CREATE INDEX event_snapshots_position_idx ON gaia.event_snapshots USING GIST (position);
-- Indice GIN per query sui campi JSONB
CREATE INDEX event_snapshots_data_idx ON gaia.event_snapshots USING GIN (data);

DO $$ BEGIN
  RAISE NOTICE 'Schema gaia creato correttamente.';
END $$;
