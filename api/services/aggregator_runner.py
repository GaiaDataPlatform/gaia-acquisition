"""
aggregator_runner.py
====================
Executes summary rules stored in the summary_rules table.

Two entry points:

  run_single_rule(app_state, rule_id)
      Runs one rule by id — called from the manual trigger in data_policy.

  aggregator_loop(app_state)
      Scheduled loop — started as asyncio.Task in the API lifespan.
      Runs all active rules every hour (aligned to the exact hour).
      Survives exceptions: logs the error and resumes on the next cycle.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from db import get_conn

log = logging.getLogger("api.aggregator")

_DAILY_HOUR_UTC = 2


# ---------------------------------------------------------------------------
# Flux query builder
# ---------------------------------------------------------------------------

def _build_flux(rule: dict, start: str, stop: str) -> str:
    measurement  = rule["source_measurement"]
    fields       = (
        rule["source_fields"]
        if isinstance(rule["source_fields"], list)
        else json.loads(rule["source_fields"])
    )
    agg_fn       = rule["agg_function"]
    agg_window   = rule["agg_window"]
    dest_meas    = rule["dest_measurement"]
    extra_filter = rule.get("source_filter") or ""

    field_expr   = " or ".join(f'r["_field"] == "{f}"' for f in fields)
    src_clause   = f"\n  |> filter(fn: (r) => {extra_filter})" if extra_filter else ""

    return (
        f'from(bucket: "gaia_live")\n'
        f"  |> range(start: {start}, stop: {stop})\n"
        f'  |> filter(fn: (r) => r["_measurement"] == "{measurement}")\n'
        f"  |> filter(fn: (r) => {field_expr}){src_clause}\n"
        f"  |> aggregateWindow(every: {agg_window}, fn: {agg_fn}, createEmpty: false)\n"
        f'  |> set(key: "_measurement", value: "{dest_meas}")\n'
        f'  |> to(bucket: "gaia_summary")'
    )


# ---------------------------------------------------------------------------
# Single rule execution
# ---------------------------------------------------------------------------

async def run_rule_once(rule: dict, app_state: Any) -> str:
    """
    Executes a single summary rule.
    Returns "ok" or an error string.
    Updates last_run_at and last_run_status in SQLite.
    """
    rule_id   = rule["id"]
    rule_name = rule["name"]

    now   = datetime.now(timezone.utc)
    stop  = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    start = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")

    flux = _build_flux(rule, start, stop)

    url     = f"{app_state.influx_url}/api/v2/query"
    headers = {
        "Authorization": f"Token {app_state.influx_token}",
        "Content-Type":  "application/vnd.flux",
        "Accept":        "application/csv",
    }
    params  = {"org": app_state.influx_org}

    status = "ok"
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(url, headers=headers, params=params, content=flux)
        if r.status_code not in (200, 204):
            status = f"error: HTTP {r.status_code} — {r.text[:200]}"
            log.error("Rule %s failed: %s", rule_name, status)
        else:
            log.info("Rule %s OK (%s → %s)", rule_name, start, stop)
    except Exception as exc:
        status = f"error: {exc}"
        log.exception("Rule %s exception", rule_name)

    run_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        async with get_conn() as conn:
            await conn.execute(
                "UPDATE summary_rules SET last_run_at = ?, last_run_status = ? WHERE id = ?",
                (run_at, status, rule_id),
            )
            await conn.commit()
    except Exception:
        log.exception("Failed to update run status for rule %s", rule_name)

    return status


# ---------------------------------------------------------------------------
# Manual trigger by rule id
# ---------------------------------------------------------------------------

async def run_single_rule(app_state: Any, rule_id: int) -> None:
    async with get_conn() as conn:
        async with conn.execute(
            "SELECT * FROM summary_rules WHERE id = ? AND is_active = 1", (rule_id,)
        ) as cur:
            row = await cur.fetchone()
    if row:
        await run_rule_once(dict(row), app_state)
    else:
        log.warning("run_single_rule: rule %d not found or inactive", rule_id)


# ---------------------------------------------------------------------------
# Scheduled loop
# ---------------------------------------------------------------------------

async def aggregator_loop(app_state: Any) -> None:
    """
    Hourly aggregation loop aligned to the exact hour.
    Sub-daily rules run every hour; daily rules only at _DAILY_HOUR_UTC UTC.
    """
    log.info("Aggregator loop started")

    while True:
        now       = datetime.now(timezone.utc)
        next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        sleep_s   = (next_hour - now).total_seconds()
        log.debug("Aggregator sleeping %.0f s until %s", sleep_s, next_hour.isoformat())

        try:
            await asyncio.sleep(sleep_s)
        except asyncio.CancelledError:
            log.info("Aggregator loop cancelled")
            return

        try:
            async with get_conn() as conn:
                async with conn.execute(
                    "SELECT * FROM summary_rules WHERE is_active = 1"
                ) as cur:
                    rules = [dict(r) for r in await cur.fetchall()]
        except Exception:
            log.exception("Aggregator: failed to load rules")
            continue

        current_hour = datetime.now(timezone.utc).hour
        is_daily_run = (current_hour == _DAILY_HOUR_UTC)

        for rule in rules:
            window         = rule["agg_window"]
            is_daily_rule  = window in ("1d", "7d")
            if is_daily_rule and not is_daily_run:
                continue
            try:
                await run_rule_once(rule, app_state)
            except Exception:
                log.exception("Aggregator: unhandled error in rule %s", rule["name"])
