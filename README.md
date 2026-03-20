# gaia-acquisition

**NMEA data acquisition and monitoring platform — R/V Gaia Blu**
v0.6.0 · Rocco De Marco, CNR IRBIM / GdL Dati Gaia Blu

---

## Overview

gaia-acquisition runs aboard the R/V Gaia Blu as a containerised Docker
stack. It listens to UDP streams from all scientific instruments, parses
NMEA 0183 and proprietary sentences, writes the results to InfluxDB, and
exposes a web-based management interface.

---

## Architecture

```
Scientific instruments (UDP broadcast/unicast)
        │
        ▼
┌───────────────────────────────────────────────────────────────┐
│  gaia-acquisition  (Docker Compose stack)                     │
│                                                               │
│  ┌────────────┐  parsed fields  ┌─────────────────────────┐   │
│  │  Ingestor  │ ──────────────► │  InfluxDB               │   │
│  │  (asyncio) │                 │  gaia_raw   (1 year)    │   │
│  └────────────┘                 │  gaia_live  (90 days)   │   │
│        │                        │  gaia_summary (forever) │   │
│        │ SQLite (/data/gaia.db) └─────────────────────────┘   │
│        ▼                                                       │
│  ┌────────────┐  REST/Jinja2   ┌─────────────────────────┐   │
│  │  FastAPI   │ ◄────────────  │  Grafana                │   │
│  │  Web UI    │                │  (anonymous read-only)  │   │
│  └────────────┘                └─────────────────────────┘   │
└───────────────────────────────────────────────────────────────┘
```

The stack exposes:
- **`:8080`** — Web UI (nginx → FastAPI)
- **`:8086`** — InfluxDB UI and API

---

## Stack containers

| Container | Image | Purpose |
|---|---|---|
| `gaia-acq-influxdb` | influxdb:2.7 | Time-series database |
| `gaia-acq-api` | gaia-acq-api:latest | Web UI + REST API (FastAPI + Jinja2) |
| `gaia-acq-ingestor` | gaia-ingestor:latest | NMEA listener + parser + InfluxDB writer |
| `gaia-acq-grafana` | grafana/grafana:10.4.2 | Live dashboards (anonymous viewer) |
| `gaia-acq-nginx` | nginx:1.25-alpine | Reverse proxy, port 8080 |

> **Note v0.6.0:** The `gaia-acq-postgres` container has been removed.
> Configuration is now stored in SQLite (`/data/gaia.db` on the
> `gaia-acquisition_sqlite_data` Docker volume).

---

## Quick start (new installation)

```bash
git clone <repo-url> gaia-acquisition
cd gaia-acquisition

cp .env.example .env
nano .env   # set passwords, tokens, SECRET_KEY

docker compose up -d --build
bash scripts/init_influxdb_buckets.sh
docker exec -it gaia-acq-api python create_admin.py

# Open http://<VM-IP>:8080
```

---

## Upgrading from v0.5.x

See `MIGRATION.md` for the full step-by-step procedure.

Summary:
1. Export PostgreSQL tables to CSV (`gaia.users`, `gaia.datasources`, etc.)
2. Apply the new code (`unzip -o gaia-acquisition-v0.6.0.zip -d .`)
3. Remove `db/init/` (`rm -rf db/init/`)
4. Run `scripts/migrate_pg_to_sqlite.py` to populate the SQLite database
5. Copy the SQLite file into the Docker volume
6. `docker compose up -d --build`
7. Stop and remove the orphan `gaia-acq-postgres` container, then remove the volume

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `INFLUXDB_ADMIN_USER` | `admin` | InfluxDB admin username |
| `INFLUXDB_ADMIN_PASSWORD` | — | InfluxDB admin password |
| `INFLUXDB_ORG` | `gaia-blu` | InfluxDB organisation |
| `INFLUXDB_ADMIN_TOKEN` | — | InfluxDB API token |
| `GRAFANA_ADMIN_USER` | `admin` | Grafana admin username |
| `GRAFANA_ADMIN_PASSWORD` | — | Grafana admin password |
| `API_SECRET_KEY` | — | Session signing key (`openssl rand -hex 32`) |
| `API_DEBUG` | `false` | Enable FastAPI debug mode |
| `INGESTOR_LOG_LEVEL` | `INFO` | Ingestor log verbosity |
| `ACQ_PORT` | `8080` | Host port for the web UI |
| `INFLUXDB_PORT` | `8086` | Host port for InfluxDB |

PostgreSQL variables (`POSTGRES_*`) have been **removed** in v0.6.0.

---

## Configuration storage (SQLite)

All runtime configuration is stored in a single SQLite file:

```
Docker volume: gaia-acquisition_sqlite_data
Container path: /data/gaia.db
Schema: db/init_sqlite.sql
```

The schema is applied at startup with `CREATE TABLE IF NOT EXISTS` — safe
to run on an already-initialised database.

### Tables

| Table | Description |
|---|---|
| `users` | Users with role (`admin`, `chief_scientist`, `operator`) |
| `datasources` | NMEA sources polled by the ingestor every 30 s |
| `summary_rules` | Aggregation rules `gaia_live` → `gaia_summary` |
| `retention_policies` | InfluxDB retention settings (applied via API) |
| `live_display_fields` | Fields shown in the Live Bar (max 8) |

### Inspecting the database

```bash
docker run --rm \
  -v gaia-acquisition_sqlite_data:/data \
  alpine sh -c "apk add -q sqlite && sqlite3 /data/gaia.db '.tables'"

# Query from host (if sqlite3 installed)
sqlite3 /var/lib/docker/volumes/gaia-acquisition_sqlite_data/_data/gaia.db \
  "SELECT username, role FROM users;"
```

---

## User roles

| Role | Permissions |
|---|---|
| `admin` | Full access: users, datasources, data policy, all pages |
| `chief_scientist` | Data export, live display, summary rules |
| `operator` | System status, data export (read-only) |

> **Note v0.6.0:** Role names changed from v0.5.x.
> `capo_missione` → `chief_scientist`, `operatore` → `operator`.
> The `viewer` role has been removed — read-only dashboard access is
> handled by Grafana anonymous viewer.

Default admin credentials (set during `create_admin.py`). **Change immediately.**

---

## Ingestor

The ingestor is an asyncio Python service (`network_mode: host`) that
reads datasource configuration from SQLite, starts one `UdpAdapter` task
per active source, routes each NMEA sentence through the parser pipeline,
and writes to InfluxDB.

### Parser pipeline

| Parser | Sentence IDs | Measurement |
|---|---|---|
| `standard.py` (pynmea2) | `*GGA`, `*GLL`, `*RMC`, `*VTG`, `*HDT`, `*THS`, `*GNS`, `*ROT`, `*MDA`, `*MWV`, `*ZDA`, `*PASHR` | `navigation`, `motion`, `meteo`, `timesync` |
| `psxn.py` | `PSXN` | `motion` |
| `pcamp.py` | `PCAMP` | `meteo` |
| `pfbox.py` | `PFBOX` | `ferrybox` |
| `pgbev.py` | `PGBEV` | `event` |
| `pgban.py` | `PGBAN` | `annotation` |

### Adding a new parser

1. Create `ingestor/parsers/<name>.py` — inherit `NmeaParserBase`, set
   `sentence_id` and `measurement`, implement `parse()`.
2. No rebuild needed — parsers are bind-mounted. Restart the ingestor:
   ```bash
   docker compose restart ingestor
   ```
3. Add tests in `tests/test_parser_<name>.py`.

### Configuration hot-reload

Datasource configuration is polled from SQLite every 30 seconds.
Adding or disabling a source in the web UI takes effect automatically
without restarting the ingestor.

---

## InfluxDB buckets

| Bucket | Retention default | Content |
|---|---|---|
| `gaia_raw` | 1 year | Raw NMEA sentences (one row per sentence) |
| `gaia_live` | 90 days | Parsed fields at full resolution |
| `gaia_summary` | Forever | Hourly/daily aggregates from summary rules |

Buckets are created by `scripts/init_influxdb_buckets.sh` (run once).

---

## Grafana dashboards

Four dashboards are provisioned automatically from
`grafana/provisioning/dashboards/`:

| Dashboard | Content | Refresh |
|---|---|---|
| Navigation | Lat/lon, heading, SOG/COG, fix quality | 5 s |
| Meteo | Wind, pressure, temperature, humidity, solar radiation | 10 s |
| Vessel Motion | Roll, pitch, heave, rate of turn | 5 s |
| Ingestor Health | Messages/min per source and sentence type, unknowns | 30 s |

Grafana is accessible at `http://<VM-IP>:8080/grafana/`.
Anonymous read-only access is enabled — no login required for dashboards.
Admin access uses `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` from `.env`.

---

## Web UI pages

| URL | Roles | Description |
|---|---|---|
| `/system-status` | all | CPU, RAM, disk, InfluxDB health, last NMEA |
| `/datasources` | all | NMEA sources with live ingestor status |
| `/dataexport` | all | CSV/JSON export from `gaia_live` |
| `/summary-export` | all | Export from `gaia_summary` by rule |
| `/live-settings` | chief_scientist+ | Configure Live Bar fields |
| `/admin/data-policy` | admin | Retention + summary rules |
| `/admin/users` | admin | User management |
| `/grafana/` | all (anonymous) | Live Grafana dashboards |

### Machine-to-machine REST API (no auth, internal network only)

```
GET /api/v1/live/{measurement}/{source}/{sentence}/{field}
GET /api/v1/live/{measurement}/{source}/{sentence}
GET /api/v1/live/{measurement}/{source}
```

Used by gaia-metadata to read live GPS position for task georeferencing.

---

## File layout — bind mounts vs baked image

| Path | Bind-mounted | Apply changes with |
|---|---|---|
| `api/templates/**/*.html` | ✓ | Immediate (Jinja2 auto-reload) |
| `api/static/css/main.css` | ✓ | Immediate |
| `api/routers/*.py` | ✓ | `docker compose restart acq-api` |
| `api/services/*.py` | ✓ | `docker compose restart acq-api` |
| `api/i18n.py` | ✓ | `docker compose restart acq-api` |
| `ingestor/parsers/*.py` | ✓ | `docker compose restart ingestor` |
| `ingestor/adapters/*.py` | ✓ | `docker compose restart ingestor` |
| `nginx/nginx.conf` | ✓ | `docker compose restart nginx` |
| `grafana/provisioning/**` | ✓ | `docker compose restart grafana` |
| `api/main.py`, `api/db.py`, `api/auth.py` | ✗ (baked) | Full rebuild |
| `ingestor/engine.py`, `ingestor/writers/` | ✗ (baked) | Full rebuild |

Full rebuild:
```bash
docker compose build acq-api && docker compose up -d acq-api
docker compose build ingestor && docker compose up -d ingestor
```

---

## Nightly InfluxDB backup

A Python script with a systemd timer exports all three buckets to
compressed CSV archives on the NFS Unity storage (`/unity/backup/ingestor`).

```bash
# Install
sudo cp scripts/influx_backup.py /opt/gaia/scripts/
sudo cp scripts/systemd/gaia-influx-backup.{service,timer} /etc/systemd/system/
sudo systemctl enable --now gaia-influx-backup.timer

# Manual run (yesterday)
sudo systemctl start gaia-influx-backup.service

# Specific date
sudo python3 /opt/gaia/scripts/influx_backup.py --date 2026-03-20
```

See `Guida_Backup_InfluxDB_gaia-acquisition.md` for full documentation.

---

## Operational commands

```bash
# Container status
docker compose ps

# Streaming logs
docker compose logs -f
docker compose logs -f ingestor
docker compose logs -f acq-api

# Restart a bind-mounted service (no rebuild)
docker compose restart acq-api
docker compose restart ingestor

# Full rebuild after changing baked files
docker compose build acq-api && docker compose up -d acq-api

# Stop (data preserved in volumes)
docker compose down

# Stop + delete ALL data (IRREVERSIBLE)
docker compose down -v
```

---

## Unit tests

```bash
cd ingestor
pip install -r ../tests/requirements-dev.txt --break-system-packages
pytest ../tests/ -v

# End-to-end smoke test (stack must be running)
python3 tests/smoke_test.py
```

---

## Changelog

### v0.6.0 (March 2026)
- **Config storage migrated from PostgreSQL to SQLite** (`aiosqlite`)
- Removed `gaia-acq-postgres` container and all `POSTGRES_*` env variables
- New unified schema `db/init_sqlite.sql` replaces `db/init/` (7 files)
- Roles renamed: `capo_missione` → `chief_scientist`, `operatore` → `operator`
- `viewer` role removed — Grafana anonymous viewer enabled
- Added `scripts/migrate_pg_to_sqlite.py` for one-shot data migration
- Added `MIGRATION.md` with upgrade procedure from v0.5.x
- Fix: `datasources` page 500 error (`last_seen_at` TEXT→datetime conversion)

### v0.5.1 (February 2026)
- English-only UI (multilanguage support removed)
- Aggregator scheduler moved from ingestor to API service
- Machine-to-machine `/api/v1/live/` endpoints

### v0.5.0 (February 2026)
- Initial production deployment on R/V Gaia Blu

---

*© 2026 Rocco De Marco*
