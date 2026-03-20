# MIGRATION.md — PostgreSQL → SQLite (gaia-acquisition v0.5.x → v0.6.0)

## Cosa cambia

| Prima (v0.5.x) | Dopo (v0.6.0) |
|---|---|
| Container `gaia-acq-postgres` (postgis/postgis:16-3.4) | Rimosso |
| Volume `gaia-acquisition_postgres_acq_data` | Rimosso dopo migrazione |
| Variabili `POSTGRES_*` in `.env` | Rimosse |
| `asyncpg` in requirements | Sostituito da `aiosqlite==0.20.0` |
| Schema in `db/init/*.sql` (7 file) | Sostituito da `db/init_sqlite.sql` (1 file) |
| Ruolo `capo_missione` | Rinominato `chief_scientist` |
| Ruolo `operatore` | Rinominato `operator` |
| Ruolo `viewer` | Rimosso — accesso Grafana anonymous viewer |

I dati InfluxDB e Grafana **non sono toccati**.

---

## Procedura di migrazione

### Passo 1 — Backup

```bash
cd ~/GaiaDataPlatform/gaia-acquisition

# Backup .env
cp .env /tmp/gaia-acq.env.bak

# Export configurazione da PostgreSQL
docker exec gaia-acq-postgres psql \
  -U "gaia" -d "gaiaacq" \
  -c "COPY (SELECT * FROM gaia.users) TO STDOUT WITH CSV HEADER" \
  > /tmp/pg_users.csv

docker exec gaia-acq-postgres psql \
  -U "gaia" -d "gaiaacq" \
  -c "COPY (SELECT * FROM gaia.datasources) TO STDOUT WITH CSV HEADER" \
  > /tmp/pg_datasources.csv

docker exec gaia-acq-postgres psql \
  -U "gaia" -d "gaiaacq" \
  -c "COPY (SELECT * FROM gaia.live_display_fields) TO STDOUT WITH CSV HEADER" \
  > /tmp/pg_live_fields.csv

docker exec gaia-acq-postgres psql \
  -U "gaia" -d "gaiaacq" \
  -c "COPY (SELECT * FROM gaia.summary_rules) TO STDOUT WITH CSV HEADER" \
  > /tmp/pg_summary_rules.csv

# Verifica che i file non siano vuoti
wc -l /tmp/pg_*.csv
```

### Passo 2 — Aggiorna il codice

```bash
# Copia i file dallo zip nella directory del progetto
# (sovrascrive i file modificati, aggiunge i nuovi)
unzip -o gaia-acquisition-v0.6.0.zip -d .

# Rimuovi la vecchia directory di init PostgreSQL
rm -rf db/init/
```

### Passo 3 — Migrazione dati

```bash
python3 scripts/migrate_pg_to_sqlite.py \
  --sqlite        /tmp/gaia_migrate.db \
  --users         /tmp/pg_users.csv \
  --datasources   /tmp/pg_datasources.csv \
  --live-fields   /tmp/pg_live_fields.csv \
  --summary-rules /tmp/pg_summary_rules.csv
```

Output atteso:
```
SQLite database initialised: /tmp/gaia_migrate.db
  users: N rows
  datasources: N rows
  live_fields: N rows
  summary_rules: N rows

=== Migration complete ===
```

Ispezione opzionale:
```bash
sqlite3 /tmp/gaia_migrate.db ".tables"
sqlite3 /tmp/gaia_migrate.db "SELECT username, role FROM users;"
sqlite3 /tmp/gaia_migrate.db "SELECT name, host, port, is_active FROM datasources;"
```

### Passo 4 — Copia il database nel volume Docker

```bash
# Ferma lo stack (volumi preservati)
docker compose down

# Crea il nuovo volume e copia il db migrato
docker run --rm \
  -v gaia-acquisition_sqlite_data:/data \
  -v /tmp:/src \
  alpine sh -c "cp /src/gaia_migrate.db /data/gaia.db && chmod 664 /data/gaia.db"
```

### Passo 5 — Avvia il nuovo stack

```bash
docker compose up -d --build
docker compose ps
```

Il container `acq-api` applica `init_sqlite.sql` all'avvio con `IF NOT EXISTS`
— è sicuro su un database già popolato.

### Passo 6 — Verifica

```bash
curl -s http://localhost:8080/health
# → {"status":"ok","stack":"acquisition"}
```

Accedi alla web UI e verifica: utenti, datasource, live bar.

Controlla i log dell'ingestor:
```bash
docker compose logs -f ingestor
# Deve mostrare "Connected to SQLite" e "Starting UDP adapter"
```

### Passo 7 — Pulizia (dopo verifica)

```bash
# Rimuovi il vecchio volume PostgreSQL
docker volume rm gaia-acquisition_postgres_acq_data
```

---

## Rollback

Se qualcosa va storto **prima del Passo 7**:

```bash
# Ripristina .env originale
cp /tmp/gaia-acq.env.bak .env

# Ripristina il codice precedente
git checkout -- .

# Rimuovi il nuovo volume sqlite (postgres ancora intatto)
docker volume rm gaia-acquisition_sqlite_data

# Riavvia con il vecchio stack
docker compose up -d --build
```

---

## Primo avvio su installazione nuova (senza migrazione)

Se installi v0.6.0 da zero (nessun dato PostgreSQL da migrare):

```bash
cp .env.example .env
nano .env          # imposta token, password, secret key

docker compose up -d --build
bash scripts/init_influxdb_buckets.sh
docker exec -it gaia-acq-api python create_admin.py
```
