"""
Aggregator — esegue le summary rules definite in gaia.summary_rules.

Strategia di esecuzione:
  - Ad ogni run, legge le regole attive da PostGIS
  - Per ogni regola costruisce una query Flux che:
      1. Legge da gaia_live nell'intervallo [last_run_at, now)
      2. Applica aggregateWindow con la funzione e finestra configurate
      3. Scrive il risultato in gaia_summary
  - Aggiorna last_run_at e last_run_status in PostGIS

Schedule (avviato dall'engine):
  - Ogni ora: esegue le regole con agg_window < 1d
  - Alle 02:00 UTC: esegue anche le regole con agg_window >= 1d

Il modulo espone anche run_rule_once() per trigger manuali dalla webapp.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
import httpx

log = logging.getLogger("aggregator")

# ---------------------------------------------------------------------------
# Flux query builder
# ---------------------------------------------------------------------------

def build_flux_query(rule: dict, start: str, stop: str) -> str:
    """
    Costruisce la query Flux per una summary rule.

    start/stop: stringhe Flux assolute come "2026-01-01T00:00:00Z"
    o relative come "-1h".
    """
    measurement = rule["source_measurement"]
    fields      = rule["source_fields"]      # list[str]
    agg_fn      = rule["agg_function"]
    agg_window  = rule["agg_window"]
    dest_meas   = rule["dest_measurement"]
    extra_filter = rule.get("source_filter") or ""

    # Field filter
    field_expr = " or ".join(f'r["_field"] == "{f}"' for f in fields)

    # Optional source filter
    source_filter_clause = f"\n  |> filter(fn: (r) => {extra_filter})" if extra_filter else ""

    query = f"""
from(bucket: "gaia_live")
  |> range(start: {start}, stop: {stop})
  |> filter(fn: (r) => r["_measurement"] == "{measurement}")
  |> filter(fn: (r) => {field_expr}){source_filter_clause}
  |> aggregateWindow(every: {agg_window}, fn: {agg_fn}, createEmpty: false)
  |> set(key: "_measurement", value: "{dest_meas}")
  |> to(bucket: "gaia_summary")
"""
    return query.strip()


# ---------------------------------------------------------------------------
# Core execution
# ---------------------------------------------------------------------------

async def run_rule_once(rule: dict, app_state: Any) -> None:
    """
    Esegue una singola summary rule.
    Chiamata sia dallo scheduler che dal trigger manuale della webapp.
    """
    rule_name = rule["name"]
    rule_id   = rule["id"]

    # Calcola finestra temporale
    now = datetime.now(timezone.utc)
    last_run = rule.get("last_run_at")

    if last_run is None:
        # Prima esecuzione: guarda indietro di 24h
        start_dt = now - timedelta(hours=24)
    else:
        # Da ultimo run a now
        start_dt = last_run if last_run.tzinfo else last_run.replace(tzinfo=timezone.utc)

    # Non processare finestre troppo strette (< 10s)
    delta = (now - start_dt).total_seconds()
    if delta < 10:
        log.debug("Rule %s: window too narrow (%.0fs), skipping", rule_name, delta)
        return

    start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    stop_str  = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    flux = build_flux_query(rule, start_str, stop_str)
    log.debug("Rule %s: executing Flux query\n%s", rule_name, flux)

    # Esegui tramite InfluxDB API
    influx_url   = app_state.influx_url
    influx_token = app_state.influx_token
    influx_org   = app_state.influx_org

    query_url = f"{influx_url}/api/v2/query?org={influx_org}"
    headers = {
        "Authorization": f"Token {influx_token}",
        "Content-Type": "application/vnd.flux",
        "Accept": "application/csv",
    }

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(query_url, content=flux, headers=headers)
            if resp.status_code not in (200, 204):
                raise RuntimeError(
                    f"InfluxDB query error {resp.status_code}: {resp.text[:200]}"
                )
        status = "ok"
        log.info("Rule %s: completed (window %.0fs → %s)", rule_name, delta, stop_str)

    except Exception as exc:
        status = f"error: {exc}"
        log.error("Rule %s failed: %s", rule_name, exc)

    # Aggiorna PostGIS
    try:
        db: asyncpg.Connection = app_state.db_conn
        await db.execute(
            """UPDATE gaia.summary_rules
               SET last_run_at = $1, last_run_status = $2
               WHERE id = $3""",
            now, status, rule_id,
        )
    except Exception as exc:
        log.warning("Could not update last_run for rule %s: %s", rule_name, exc)


# ---------------------------------------------------------------------------
# Scheduler loop
# ---------------------------------------------------------------------------

_HOURLY_INTERVAL   = 3600       # ogni ora per regole sub-daily
_DAILY_HOUR_UTC    = 2          # ora UTC per regole daily


def _is_daily_window(window: str) -> bool:
    """Restituisce True se la finestra è giornaliera o superiore."""
    return window in ("1d", "7d", "30d") or window.endswith("d")


async def aggregator_loop(app_state: Any) -> None:
    """
    Loop principale dello scheduler aggregator.
    Viene avviato come task asyncio dall'engine dell'ingestor.
    """
    log.info("Aggregator scheduler started — hourly interval=%ds, daily hour=%d UTC",
             _HOURLY_INTERVAL, _DAILY_HOUR_UTC)

    last_daily_date: datetime | None = None

    while True:
        now = datetime.now(timezone.utc)

        # Carica regole attive da DB
        try:
            db: asyncpg.Connection = app_state.db_conn
            rules = await db.fetch(
                "SELECT * FROM gaia.summary_rules WHERE is_active = TRUE"
            )
        except Exception as exc:
            log.warning("Aggregator: could not load rules: %s", exc)
            await asyncio.sleep(60)
            continue

        # Determina se eseguire anche le daily
        run_daily = (
            now.hour == _DAILY_HOUR_UTC
            and (last_daily_date is None or last_daily_date.date() < now.date())
        )

        if run_daily:
            last_daily_date = now
            log.info("Aggregator: running ALL rules (including daily)")
        else:
            log.debug("Aggregator: running sub-daily rules only")

        for row in rules:
            rule = dict(row)
            is_daily = _is_daily_window(rule["agg_window"])

            if is_daily and not run_daily:
                continue   # daily rules skipped outside daily window

            try:
                await run_rule_once(rule, app_state)
            except Exception as exc:
                log.error("Aggregator: unexpected error in rule %s: %s", rule["name"], exc)

        # Attendi prossimo ciclo
        # Calcola sleep fino alla prossima ora esatta per allineamento
        next_run = (now + timedelta(seconds=_HOURLY_INTERVAL)).replace(
            minute=0, second=0, microsecond=0
        )
        sleep_secs = max(60, (next_run - datetime.now(timezone.utc)).total_seconds())
        log.debug("Aggregator: next run in %.0fs at %s UTC",
                  sleep_secs, next_run.strftime("%H:%M"))
        await asyncio.sleep(sleep_secs)
