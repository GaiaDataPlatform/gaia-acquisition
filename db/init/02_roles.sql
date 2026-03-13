-- =============================================================================
-- 02_roles.sql
-- Ruoli applicativi e permessi
-- =============================================================================

-- Ruolo read-only per pg_tileserv (futuro stack metadata).
-- Usa current_database() per non dipendere dal nome del DB in .env.

CREATE ROLE tileserv_ro WITH LOGIN PASSWORD 'tileserv_readonly_pwd';
DO $$
BEGIN
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO tileserv_ro', current_database());
END $$;
GRANT USAGE ON SCHEMA gaia TO tileserv_ro;
-- I permessi sulle singole tabelle verranno aggiunti dopo la creazione (script 04)

DO $$ BEGIN
  RAISE NOTICE 'Ruoli applicativi creati.';
END $$;
