-- =============================================================================
-- 01_extensions.sql
-- Estensioni e schema iniziale PostGIS
-- Eseguito automaticamente da docker-entrypoint-initdb.d al primo avvio
-- =============================================================================

-- Estensioni necessarie
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Schema dedicato alla piattaforma (separato da public per chiarezza)
CREATE SCHEMA IF NOT EXISTS gaia;

-- Impostazione search_path di default per l'utente applicativo
ALTER ROLE gaia SET search_path TO gaia, public;

-- Messaggio di conferma
DO $$ BEGIN
  RAISE NOTICE 'Estensioni PostGIS e schema gaia creati correttamente.';
END $$;
