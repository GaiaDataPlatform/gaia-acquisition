# Gaia Data Platform — Acquisition Stack

**v0.5.1** · GdL Dati · R/V Gaia Blu

A containerised data acquisition and monitoring platform for oceanographic research vessels.
Designed to run on a virtual machine aboard the vessel's onboard datacenter, it ingests
real-time NMEA and proprietary instrument streams, stores them in InfluxDB, exposes a
web-based management interface, and provides live dashboards via Grafana.

---

## Architecture

```
Instruments (UDP/TCP)
    │
    ▼
┌─────────────────────────────────────────────────────────┐
│  gaia-acquisition  (Docker Compose stack)               │
│                                                         │
│  ┌──────────┐   parsed data  ┌──────────────────────┐   │
│  │ Ingestor │ ─────────────► │  InfluxDB            │   │
│  │  (UDP)   │                │  gaia_raw  (1 yr)    │   │
│  └──────────┘                │  gaia_live (90 days) │   │
│                              │  gaia_summary (3 yr) │   │
│  ┌──────────┐                └──────────────────────┘   │
│  │ FastAPI  │ ◄──── REST ─────────────┘                 │
│  │   Web UI │                                           │
│  └──────────┘   ┌──────────┐   ┌──────────────────────┐ │
│       │         │ Grafana  │   │  PostgreSQL          │ │
│       └────────►│Dashboards│   │  (config & metadata) │ │
│                 └──────────┘   └──────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

The stack exposes:
- **`:8080`** — Web UI (nginx → FastAPI)
- **`:8086`** — InfluxDB UI and API (internal + optional admin access)

---

## Features

### NMEA Ingestor
- Multi-source UDP/TCP listener with per-source parser dispatch
- Standard NMEA sentences via `pynmea2` (GGA, RMC, MWV, ZDA, …)
- **Proprietary parsers** for Gaia Blu instruments:
  - `$PSXN` — Kongsberg Seapath (position, heading, motion)
  - `$PCAMP` — Campbell Scientific meteorological station
  - `$PFBOX` — FerryBox SBE45 (60 fields: T, S, O₂, fluorescence, …)
  - `$PGBEV` — Gaia Blu campaign events (CTD casts, ROV dives, …)
  - `$PGBAN` — Gaia Blu annotations (warnings, notes, operator log)
- Three-bucket InfluxDB strategy: raw archive, live working set, summary
- Hourly aggregation scheduler (`gaia_live` → `gaia_summary`)

### Web Interface
- **System Status** — container health, InfluxDB connectivity, NMEA last-seen, host CPU/RAM/disk, Docker volumes
- **Data Sources** — live datasource management with real-time ingestor status poll
- **Data Export** — two-step wizard to export `gaia_live` data (CSV/JSON, configurable interval)
- **Summary Export** — export pre-aggregated data from `gaia_summary` by rule
- **Live Bar** — configurable live field display in the navigation bar (up to N fields)
- **Data Policy** — InfluxDB retention management and summary aggregation rule editor
- **Admin** — user management (roles: admin, chief_scientist, operator, viewer)

### Machine-to-Machine API
```
GET /api/v1/live/{measurement}/{source}/{sentence}/{field}
GET /api/v1/live/{measurement}/{source}/{sentence}
GET /api/v1/live/{measurement}/{source}
```
Returns the latest value(s) from `gaia_live`. Designed for inter-stack consumption
(e.g. `gaia-activities` on the same VM). No authentication required on the internal network.

### Backup
Nightly InfluxDB backup script with systemd timer, exporting to NFS (Unity XT380 on board).
See [`scripts/systemd/INSTALL.md`](../scripts/systemd/INSTALL.md).

---

## Stack Components

| Container | Image | Purpose |
|-----------|-------|---------|
| `gaia-acq-influxdb` | influxdb:2.7 | Time-series database |
| `gaia-acq-postgres` | postgres:15 | Configuration, users, rules |
| `gaia-acq-api` | custom (FastAPI) | Web UI + REST API |
| `gaia-acq-ingestor` | custom (Python) | NMEA listener + writer |
| `gaia-acq-grafana` | grafana/grafana | Live dashboards |
| `gaia-acq-nginx` | nginx:alpine | Reverse proxy, port 8080 |

---

## Quick Start

```bash
cp .env.example .env
# Edit .env: set passwords, tokens, secret key
nano .env

docker compose up -d --build
bash scripts/init_influxdb_buckets.sh
docker exec -it gaia-acq-api python create_admin.py

# Open http://<host>:8080
```

Full installation guide: [`docs/INSTALL.md`](INSTALL.md)

---

## Adding a Custom Parser

1. Create `ingestor/parsers/<name>.py` — inherit `NmeaParserBase`, define `sentence_id`, `measurement`, and `parse()`.
2. No rebuild needed — parsers directory is bind-mounted. Restart the ingestor:
   ```bash
   docker compose restart ingestor
   ```
3. Add tests in `tests/test_parser_<name>.py` following the pattern in `test_pipeline_dispatch.py`.

---

## Data Schema

Measurement tags common to all entries:

| Tag | Example | Description |
|-----|---------|-------------|
| `source_id` | `Seapath` | Datasource name as configured in the UI |
| `sentence_type` | `GPGGA` | NMEA sentence identifier |

Fields and measurements depend on the parser. Full reference: [`DATA_SCHEMA_gaia_acquisition.md`](../DATA_SCHEMA_gaia_acquisition.md).

---

## Development

```bash
# Unit tests
pytest tests/ -v

# End-to-end smoke test (stack must be running)
python3 tests/smoke_test.py
```

See [`tests/README.md`](../tests/README.md) for details.

---

## Repository Structure

```
gaia-acquisition/
├── api/                    # FastAPI application (baked + bind-mount split)
│   ├── routers/            # Route handlers (bind mount)
│   ├── services/           # Background services (bind mount)
│   ├── templates/          # Jinja2 HTML templates (bind mount, live reload)
│   ├── static/             # CSS / JS assets
│   └── i18n.py             # UI strings (English)
├── ingestor/               # NMEA ingestor
│   ├── parsers/            # Parser plugins (bind mount)
│   ├── adapters/           # Network adapters (UDP/TCP)
│   └── writers/            # InfluxDB writer
├── db/init/                # PostgreSQL schema (7 SQL files)
├── grafana/provisioning/   # Grafana datasources + dashboards
├── nginx/                  # nginx reverse proxy config
├── scripts/                # Utility scripts (backup, init, reset)
│   └── systemd/            # systemd timer units for backup
├── tests/                  # pytest suite + smoke test
├── docs/                   # Documentation
│   ├── README.md           # This file
│   └── INSTALL.md          # Full installation guide
├── docker-compose.yml
└── .env.example
```

---

## Context

**R/V Gaia Blu** is a CNR (National Research Council of Italy) oceanographic research vessel. 
The vessel carries multibeam sonar (Kongsberg EM2040/712/304),
scientific echosounders (EK60/EA600), ADCPs, CTD (Sea-Bird SBE 911+), sub-bottom profiler
(Knudsen 3260), FerryBox, and various autonomous sensors. This platform handles the continuous
data streams produced by navigational and environmental sensors during ocean campaigns.

---

## License

©2026 Rocco De Marco,CNR IRBIM Ancona. Internal research infrastructure — see repository license file.
