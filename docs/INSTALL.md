# gaia-acquisition — Installation Guide
**v0.5.1 · March 2026**

---

## Prerequisites

- Docker ≥ 24 and the Docker Compose plugin (`docker compose version`)
- User in the `docker` group or `sudo` access
- Ports `8080` and `8086` free on the host

---

## ⚠️ Important note on PostgreSQL volumes

PostgreSQL runs the `db/init/` scripts **only on an empty volume**. If a volume
named `gaia-acquisition_postgres_acq_data` already exists from a previous
installation, the container starts but the `gaia.datasources` schema is not
created — the ingestor will crash with an `UndefinedTableError`.

**Always use the reset script for a clean installation:**
```bash
bash scripts/reset_and_restart.sh
```
Or remove the volume manually before `docker compose up`:
```bash
docker compose down
docker volume rm gaia-acquisition_postgres_acq_data
docker compose up -d
```

---

## 0. Remove a previous installation

Only if an existing installation is present. **This deletes all data.**

```bash
# Shortcut: use the included script
bash scripts/reset_and_restart.sh

# Or manually:
docker compose down -v --remove-orphans
docker image rm gaia-acq-api:latest gaia-ingestor:latest 2>/dev/null || true
```

---

## 1. Copy the package to the server

```bash
# From local machine
scp gaia-acquisition-v0.5.1.zip user@gaiadataplatform:~

# On the server
cd ~
unzip gaia-acquisition-v0.5.1.zip
cd gaia-acquisition
```

---

## 2. Configure .env

```bash
cp .env.example .env
nano .env
```

**Required** fields to customise:

| Variable | Example |
|----------|---------|
| `INFLUXDB_ADMIN_PASSWORD` | `Gaia2026!influx` |
| `INFLUXDB_ADMIN_TOKEN` | token ≥ 32 characters |
| `POSTGRES_PASSWORD` | `Gaia2026!pg` |
| `GRAFANA_ADMIN_PASSWORD` | `Gaia2026!grafana` |
| `API_SECRET_KEY` | random string ≥ 32 characters |

Ports `ACQ_PORT=8080` and `INFLUXDB_PORT=8086` only need to change if
they are already occupied on the host.

---

## 3. First start

```bash
docker compose up -d --build
docker compose ps        # wait until all containers show "Up"
```

Expected output after ~90 seconds:

```
gaia-acq-influxdb   Up (healthy)   0.0.0.0:8086->8086/tcp
gaia-acq-postgres   Up (healthy)   127.0.0.1:5433->5432/tcp
gaia-acq-api        Up (healthy)
gaia-acq-grafana    Up (healthy)
gaia-acq-nginx      Up             0.0.0.0:8080->8080/tcp
gaia-acq-ingestor   Up
```

---

## 4. Create InfluxDB buckets

```bash
bash scripts/init_influxdb_buckets.sh
```

---

## 5. Create the first admin user

```bash
docker exec -it gaia-acq-api python create_admin.py
```

---

## 6. Verify

```bash
curl -s http://localhost:8080/health
# → {"status":"ok","stack":"acquisition"}
```

Browser: **http://\<VM-IP\>:8080** → login → System Status

---

## Bind-mount structure

These host-side files are mounted **directly** into the container.
They do not require an image rebuild when modified.

```
gaia-acquisition/
│
├── api/
│   ├── routers/          ← bind mount /app/routers
│   ├── services/         ← bind mount /app/services
│   ├── templates/        ← bind mount /app/templates     [live, no restart]
│   └── static/css/       ← bind mount /app/static/css    [live, no restart]
│
├── ingestor/
│   ├── parsers/          ← bind mount /app/parsers
│   └── adapters/         ← bind mount /app/adapters
│
├── nginx/nginx.conf      ← bind mount /etc/nginx/nginx.conf
├── grafana/provisioning/ ← bind mount /etc/grafana/provisioning
└── db/init/              ← bind mount (first postgres start only)
```

**How to apply changes:**

| Modified file | How to apply |
|---------------|-------------|
| `api/templates/**/*.html` | **Immediate** — Jinja2 reads from disk on every request |
| `api/static/css/main.css` | **Immediate** — static file served directly |
| `api/routers/*.py` | `docker compose restart acq-api` (~3 s) |
| `api/services/*.py` | `docker compose restart acq-api` (~3 s) |
| `ingestor/parsers/*.py` | `docker compose restart ingestor` (~3 s) |
| `ingestor/adapters/*.py` | `docker compose restart ingestor` (~3 s) |
| `nginx/nginx.conf` | `docker compose restart nginx` (~2 s) |
| `grafana/provisioning/*.yml` | `docker compose restart grafana` (~5 s) |
| `grafana/provisioning/dashboards/*.json` | `docker compose restart grafana` (~5 s) |
| `api/main.py`, `auth.py`, `db.py` | `docker compose build acq-api && docker compose up -d` |
| `ingestor/engine.py`, `writers/` | `docker compose build ingestor && docker compose up -d` |
| `.env` | `docker compose up -d` (re-reads variables) |

---

## Daily operational commands

```bash
# Container status
docker compose ps

# Streaming logs
docker compose logs -f
docker compose logs -f ingestor     # ingestor only
docker compose logs -f acq-api      # API only

# Quick restart after router/parser changes (no rebuild)
docker compose restart acq-api
docker compose restart ingestor

# Rebuild after main.py / engine.py changes
docker compose build acq-api && docker compose up -d acq-api
docker compose build ingestor && docker compose up -d ingestor

# Stop (data preserved)
docker compose down

# Stop + delete all data (IRREVERSIBLE)
docker compose down -v
```

---

## Troubleshooting

**`column "parser_hint" does not exist`**
PostgreSQL volume from an older version with a different schema.
→ `docker compose down -v && docker compose up -d --build`

**Redirect to `/campaigns` after login**
Old API image still in use.
→ `docker compose build acq-api && docker compose up -d acq-api`

**nginx unhealthy after 2+ minutes**
→ `docker compose logs acq-api` to see the real API error.

**Ingestor crash-looping**
→ Check InfluxDB token and PostgreSQL password in `.env`.
→ `docker compose logs ingestor` for the full error.

**Template changes not visible**
→ Verify bind mount is active: `docker exec gaia-acq-api ls /app/templates/`
→ Hard-refresh the browser (Ctrl+Shift+R).
