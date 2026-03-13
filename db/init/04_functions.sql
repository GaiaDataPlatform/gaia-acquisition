-- =============================================================================
-- 04_functions.sql
-- Trigger, funzioni e permessi finali
-- =============================================================================

SET search_path TO gaia, public;

-- ---------------------------------------------------------------------------
-- TRIGGER: updated_at automatico
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION gaia.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER users_updated_at
    BEFORE UPDATE ON gaia.users
    FOR EACH ROW EXECUTE FUNCTION gaia.set_updated_at();

CREATE TRIGGER datasources_updated_at
    BEFORE UPDATE ON gaia.datasources
    FOR EACH ROW EXECUTE FUNCTION gaia.set_updated_at();

CREATE TRIGGER campaigns_updated_at
    BEFORE UPDATE ON gaia.campaigns
    FOR EACH ROW EXECUTE FUNCTION gaia.set_updated_at();

CREATE TRIGGER activities_updated_at
    BEFORE UPDATE ON gaia.activities
    FOR EACH ROW EXECUTE FUNCTION gaia.set_updated_at();

-- ---------------------------------------------------------------------------
-- FUNZIONE: numerazione progressiva attività per campagna e tipo
-- Calcola il prossimo sequential_number (1, 2, 3, ...)
-- per la combinazione campaign_id + activity_type_id
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION gaia.assign_sequential_number()
RETURNS TRIGGER AS $$
BEGIN
    SELECT COALESCE(MAX(sequential_number), 0) + 1
    INTO NEW.sequential_number
    FROM gaia.activities
    WHERE campaign_id = NEW.campaign_id
      AND activity_type_id = NEW.activity_type_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER activities_sequential_number
    BEFORE INSERT ON gaia.activities
    FOR EACH ROW EXECUTE FUNCTION gaia.assign_sequential_number();

-- ---------------------------------------------------------------------------
-- FUNZIONE: aggiornamento geometria attività
-- Chiamata da FastAPI dopo ogni evento con snapshot GPS
-- Aggiorna geom su activities:
--   - Stazioni (is_transect=FALSE): POINT dal primo evento con GPS
--   - Transetti (is_transect=TRUE):  LINESTRING dal primo all'ultimo evento con GPS
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION gaia.update_activity_geometry(p_activity_id UUID)
RETURNS VOID AS $$
DECLARE
    v_is_transect BOOLEAN;
    v_first_pos   GEOMETRY;
    v_last_pos    GEOMETRY;
BEGIN
    -- Recupera tipo attività
    SELECT at.is_transect INTO v_is_transect
    FROM gaia.activities a
    JOIN gaia.activity_types at ON at.id = a.activity_type_id
    WHERE a.id = p_activity_id;

    IF v_is_transect THEN
        -- Transetto: linea da primo a ultimo punto con GPS
        SELECT
            (array_agg(es.position ORDER BY e.event_time ASC))[1],
            (array_agg(es.position ORDER BY e.event_time DESC))[1]
        INTO v_first_pos, v_last_pos
        FROM gaia.events e
        JOIN gaia.event_snapshots es ON es.event_id = e.id
        WHERE e.activity_id = p_activity_id
          AND es.position IS NOT NULL;

        IF v_first_pos IS NOT NULL AND v_last_pos IS NOT NULL
           AND NOT ST_Equals(v_first_pos, v_last_pos) THEN
            UPDATE gaia.activities
            SET geom = ST_MakeLine(v_first_pos, v_last_pos)
            WHERE id = p_activity_id;
        ELSIF v_first_pos IS NOT NULL THEN
            -- Solo un punto disponibile: salva come punto temporaneo
            UPDATE gaia.activities SET geom = v_first_pos WHERE id = p_activity_id;
        END IF;
    ELSE
        -- Stazione: punto dal primo evento con GPS
        SELECT es.position INTO v_first_pos
        FROM gaia.events e
        JOIN gaia.event_snapshots es ON es.event_id = e.id
        WHERE e.activity_id = p_activity_id
          AND es.position IS NOT NULL
        ORDER BY e.event_time ASC
        LIMIT 1;

        IF v_first_pos IS NOT NULL THEN
            UPDATE gaia.activities SET geom = v_first_pos WHERE id = p_activity_id;
        END IF;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- VISTE per pg_tileserv
-- Esposte come layer MVT nella mappa OpenLayers
-- ---------------------------------------------------------------------------

-- Vista stazioni (attività puntuali con geometria)
CREATE OR REPLACE VIEW gaia.v_stations AS
SELECT
    a.id,
    a.sequential_number,
    a.label,
    a.notes,
    a.status,
    a.opened_at,
    a.closed_at,
    at.name        AS activity_type,
    at.color       AS type_color,
    c.code         AS campaign_code,
    c.name         AS campaign_name,
    a.geom
FROM gaia.activities a
JOIN gaia.activity_types at ON at.id = a.activity_type_id
JOIN gaia.campaigns c ON c.id = a.campaign_id
WHERE at.is_transect = FALSE
  AND a.geom IS NOT NULL;

COMMENT ON VIEW gaia.v_stations IS 'Stazioni puntuali con geometria — esposta come layer MVT da pg_tileserv';

-- Vista transetti (attività lineari con geometria)
CREATE OR REPLACE VIEW gaia.v_transects AS
SELECT
    a.id,
    a.sequential_number,
    a.label,
    a.notes,
    a.status,
    a.opened_at,
    a.closed_at,
    at.name        AS activity_type,
    at.color       AS type_color,
    c.code         AS campaign_code,
    c.name         AS campaign_name,
    a.geom
FROM gaia.activities a
JOIN gaia.activity_types at ON at.id = a.activity_type_id
JOIN gaia.campaigns c ON c.id = a.campaign_id
WHERE at.is_transect = TRUE
  AND a.geom IS NOT NULL;

COMMENT ON VIEW gaia.v_transects IS 'Transetti lineari con geometria — esposta come layer MVT da pg_tileserv';

-- ---------------------------------------------------------------------------
-- PERMESSI per il ruolo tileserv_ro (pg_tileserv)
-- ---------------------------------------------------------------------------

GRANT SELECT ON gaia.v_stations  TO tileserv_ro;
GRANT SELECT ON gaia.v_transects TO tileserv_ro;
-- pg_tileserv ha bisogno di leggere anche le tabelle base per le viste
GRANT SELECT ON gaia.activities      TO tileserv_ro;
GRANT SELECT ON gaia.activity_types  TO tileserv_ro;
GRANT SELECT ON gaia.campaigns       TO tileserv_ro;

DO $$ BEGIN
  RAISE NOTICE 'Trigger, funzioni e permessi configurati correttamente.';
END $$;
