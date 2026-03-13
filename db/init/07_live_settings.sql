-- =============================================================================
-- Migration 007 — Live Display Settings
-- Configurazione globale dei campi mostrati nella live bar
-- =============================================================================

CREATE TABLE IF NOT EXISTS gaia.live_display_fields (
    id          SERIAL PRIMARY KEY,
    position    INTEGER NOT NULL DEFAULT 0,  -- ordine di visualizzazione (0 = primo)
    channel     TEXT    NOT NULL UNIQUE,     -- es. "SEAPATH.GPGGA.lat"
    label       TEXT    NOT NULL,            -- es. "Lat" (auto-generata, editabile)
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);

COMMENT ON TABLE gaia.live_display_fields IS
    'Campi InfluxDB selezionati per la live bar in cima alla GUI. Max 8 campi.';
