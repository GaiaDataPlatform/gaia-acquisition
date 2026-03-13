"""
aggregator_runner.py
====================
Esegue le summary rules definite in gaia.summary_rules.

Due funzioni principali:

  run_rule_once(rule, app_state)
      Esegue una singola regola — usata dal trigger manuale in data_policy.

  aggregator_loop(app_state)
      Loop schedulato — avviato come asyncio.Task nel lifespan dell'API.
      Esegue tutte le regole attive ogni ora (allineato all'ora esatta).
      In caso di eccezione non termina: logga l'errore e riprende al ciclo successivo.

Entrambe le funzioni costruiscono la stessa query Flux:
  gaia_live → aggregateWindow → gaia_summary
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from db import get_pool

log = logging.getLogger("api.aggregator")

# Finestra oraria: regole sub-daily ogni ora esatta; daily alle 02:00 UTC
_DAILY_HOUR_UTC = 2


# ---------------------------------------------------------------------------
# Flux query builder
# ---------------------------------------------------------------------------

def _build_flux(rule: dict, start: str, stop: str) -> str:
    """
    Costruisce la query Flux per una summary rule.

    Legge da gaia_live il measurement sorgente, filtra i campi richiesti,
    applica aggregateWindow e scrive il risultato in gaia_summary.
    """
    measurement  = rule["source_measurement"]
    fields       = rule["source_fields"]          # list[str]
    agg_fn       = rule["agg_function"]
    agg_window   = rule["agg_window"]
    dest_meas    = rule["dest_measurement"]
    extra_filter = rule.get("source_filter") or ""

    field_expr   = " or ".join(f'r["_field"] == "{f}"' for f in fields)
    src_clause   = f"\n  |> filter(fn: (r) => {extra_filter})" if extra_filter else ""

    return f"""
from(bucket: "gaia_live")
  |> range(start: {start}, stop: {stop})
  |> filter(fn: (r) => r["_measurement"] == "{measurement}")
  |> filter(fn: (r) => {field_expr}){src_clause}
  |> aggregateWindow(every: {agg_window}, fn: {agg_fn}, createEmpty: false)
  |> set(key: "_measurement", value: "{dest_meas}")
  |> to(bucket: "gaia_summary")
""".strip()


# ---------------------------------------------------------------------------
# Single rule execution
# ---------------------------------------------------------------------------

async def run_rule_once(rule: dict, app_state: Any) -> str:
    """
    Esegue una singola summary rule.
    Restituisce "ok" o una stringa di errore.
    Aggiorna last_run_at e last_run_status in PostgreSQL.
    """
    rule_id   = rule["id"]
    rule_name = rule["name"]
    now       = datetime.now(timezone.utc)
    last_run  = rule.get("last_run_at")

    # Calcola finestra temporale: da ultimo run (o -24h) a now
    if last_run is None:
        start_dt = now - timedelta(hours=24)
    else:
        start_dt = last_run if last_run.tzinfo else last_run.replace(tzinfo=timezone.utc)

    delta = (now - start_dt).total_seconds()
    if delta < 10:
        log.debug("Rule %s: window too narrow (%.0fs), skipping", rule_name, delta)
        return "skipped"

    start_str = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    stop_str  = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    flux      = _build_flux(rule, start_str, stop_str)

    log.debug("Rule %s: query window %s → %s", rule_name, start_str, stop_str)

    headers = {
        "Authorization": f"Token {app_state.influx_token}",
        "Content-Type":  "application/vnd.flux",
        "Accept":        "application/csv",
    }
    query_url = f"{app_state.influx_url}/api/v2/query?org={app_state.influx_org}"

    try:
        async with httpx.AsyncClient(timeout=60) as client:
            resp = await client.post(query_url, content=flux.encode(), headers=headers)
            if resp.status_code not in (200, 204):
                raise RuntimeError(f"InfluxDB {resp.status_code}: {resp.text[:300]}")
        status = "ok"
        log.info("Rule %s: ok (window %.0fs)", rule_name, delta)
    except Exception as exc:
        status = f"error: {exc}"
        log.error("Rule %s failed: %s", rule_name, exc)

    # Aggiorna stato in PostgreSQL
    try:
        pool = get_pool()
        async with pool.acquire() as db:
            await db.execute(
                """UPDATE gaia.summary_rules
                   SET last_run_at=$1, last_run_status=$2 WHERE id=$3""",
                now, status, rule_id,
            )
    except Exception as exc:
        log.warning("Could not update last_run for rule %s: %s", rule_name, exc)

    return status


# ---------------------------------------------------------------------------
# Scheduler loop (avviato nel lifespan di main.py)
# ---------------------------------------------------------------------------

async def aggregator_loop(app_state: Any) -> None:
    """
    Loop schedulato — eseguito come asyncio.Task nel lifespan dell'API.

    Logica di scheduling:
      - Sub-daily rules (finestre < 1d): eseguite ogni ora esatta
      - Daily rules (finestre 1d, 7d, 30d…): eseguite solo alle 02:00 UTC

    Il loop non termina mai per eccezioni interne: logga l'errore e riprende
    al ciclo successivo. Termina solo se il Task viene cancellato (shutdown API).
    """
    log.info("Aggregator scheduler started (daily hour: %02d:00 UTC)", _DAILY_HOUR_UTC)
    last_daily_date: datetime | None = None

    while True:
        now = datetime.now(timezone.utc)
        run_daily = (
            now.hour == _DAILY_HOUR_UTC
            and (last_daily_date is None or last_daily_date.date() < now.date())
        )

        # Carica regole attive
        try:
            pool = get_pool()
            async with pool.acquire() as db:
                rules = await db.fetch(
                    "SELECT * FROM gaia.summary_rules WHERE is_active = TRUE ORDER BY name"
                )
        except Exception as exc:
            log.warning("Aggregator: cannot load rules from DB: %s — retry in 60s", exc)
            await asyncio.sleep(60)
            continue

        if not rules:
            log.debug("Aggregator: no active rules")
        else:
            if run_daily:
                last_daily_date = now
                log.info("Aggregator: running ALL rules (%d total)", len(rules))
            else:
                log.info("Aggregator: running sub-daily rules (hour %02d UTC)", now.hour)

            for row in rules:
                rule = dict(row)
                is_daily = _is_daily_window(rule["agg_window"])
                if is_daily and not run_daily:
                    continue
                try:
                    await run_rule_once(rule, app_state)
                except Exception as exc:
                    # Never let a single rule crash the whole loop
                    log.error("Aggregator: unexpected error in rule '%s': %s",
                              rule.get("name", "?"), exc)

        # Calcola sleep fino alla prossima ora esatta
        next_run = (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        sleep_secs = max(30, (next_run - datetime.now(timezone.utc)).total_seconds())
        log.info("Aggregator: next run at %s UTC (%.0fs)",
                 next_run.strftime("%H:%M"), sleep_secs)
        await asyncio.sleep(sleep_secs)


def _is_daily_window(window: str) -> bool:
    """True se la finestra è giornaliera o superiore (1d, 7d, 30d…)."""
    try:
        return window.endswith("d") and int(window[:-1]) >= 1
    except (ValueError, AttributeError):
        return False
