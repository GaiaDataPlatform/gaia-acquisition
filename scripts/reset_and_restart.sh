#!/usr/bin/env bash
# =============================================================================
# reset_and_restart.sh
# Installazione pulita: rimuove tutti i volumi dati e riparte da zero.
# ATTENZIONE: cancella tutti i dati (InfluxDB, PostgreSQL, Grafana).
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/.."

echo "╔══════════════════════════════════════════════════════════════╗"
echo "║  gaia-acquisition — Reset completo e riavvio pulito         ║"
echo "║  ATTENZIONE: tutti i dati verranno cancellati               ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""
read -rp "Sei sicuro? Scrivi 'si' per continuare: " CONFIRM
[[ "$CONFIRM" != "si" ]] && echo "Annullato." && exit 0

echo ""
echo "→ Fermo i container..."
docker compose down --remove-orphans 2>/dev/null || true

echo "→ Rimuovo i volumi dati..."
docker volume rm \
  gaia-acquisition_postgres_acq_data \
  gaia-acquisition_influxdb_data \
  gaia-acquisition_influxdb_config \
  gaia-acquisition_grafana_data \
  2>/dev/null || true

echo "→ Avvio (rebuild immagini se necessario)..."
docker compose up -d --build

echo ""
echo "→ Attendo che i servizi siano healthy..."
for i in $(seq 1 24); do
  sleep 5
  HEALTHY=$(docker compose ps --format json 2>/dev/null \
    | python3 -c "import sys,json; data=sys.stdin.read(); rows=[json.loads(l) for l in data.strip().split('\n') if l]; print(sum(1 for r in rows if 'healthy' in r.get('Health','')))" 2>/dev/null || echo 0)
  echo "  ($((i*5))s) Container healthy: $HEALTHY"
  [[ "$HEALTHY" -ge 3 ]] && break
done

echo ""
echo "→ Creo bucket gaia_raw..."
bash scripts/init_influxdb_buckets.sh

echo ""
echo "→ Crea l'utente admin:"
docker exec -it gaia-acq-api python create_admin.py

echo ""
echo "✓ Reset completato. Accedi su http://$(hostname -I | awk '{print $1}'):${ACQ_PORT:-8080}"
