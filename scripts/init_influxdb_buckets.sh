#!/usr/bin/env bash
# Crea i bucket InfluxDB necessari alla piattaforma.
# Eseguire UNA SOLA VOLTA dopo il primo avvio dei container,
# oppure ri-eseguire in sicurezza: i bucket già esistenti vengono ignorati.
#
#   bash scripts/init_influxdb_buckets.sh
#
set -euo pipefail

if [[ ! -f .env ]]; then
  echo "ERROR: .env non trovato. Eseguire da gaia-acquisition/"
  exit 1
fi
source .env

PORT=${INFLUXDB_PORT:-8086}
ORG="${INFLUXDB_ORG:-gaia-blu}"
TOKEN="${INFLUXDB_ADMIN_TOKEN}"

# Wrapper: crea un bucket, ignora silenziosamente se già esistente.
create_bucket() {
  local name="$1"
  local retention="$2"
  local desc="$3"
  echo "→ Bucket: ${name}  (retention: ${retention}, ${desc})"
  docker exec gaia-acq-influxdb influx bucket create \
    --name      "${name}" \
    --org       "${ORG}" \
    --retention "${retention}" \
    --token     "${TOKEN}" \
    2>&1 | grep -v "already exists" || true
}

echo ""
echo "=== Inizializzazione bucket InfluxDB su http://localhost:${PORT} ==="
echo ""

# gaia_raw — sentenze NMEA grezze; retention 365 giorni di default
create_bucket "gaia_raw"     "8760h"  "dati raw NMEA"

# gaia_live — campi parsati, risoluzione piena; retention 90 giorni di default
# (creato anche da docker-compose via DOCKER_INFLUXDB_INIT_BUCKET,
#  questo comando è idempotente)
create_bucket "gaia_live"    "2160h"  "dati parsati real-time"

# gaia_summary — aggregati orari/giornalieri; retention 3 anni di default
create_bucket "gaia_summary" "26280h" "aggregati a lungo termine"

echo ""
echo "✓ Tutti i bucket sono pronti."
echo ""
echo "Bucket presenti:"
docker exec gaia-acq-influxdb influx bucket list \
  --org   "${ORG}" \
  --token "${TOKEN}" \
  2>/dev/null || true
