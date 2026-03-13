"""
Router: Data Policy Manager  (/admin/data-policy)

Gestisce:
  - Retention policies dei bucket InfluxDB
  - Summary rules (gaia_live → gaia_summary)

Endpoint di discovery (htmx):
  GET /admin/data-policy/influx/measurements
      → Restituisce i measurement presenti in gaia_live
        (usa schema.measurements() di InfluxDB)
  GET /admin/data-policy/influx/fields
      → Restituisce i field keys per un measurement dato (?measurement=X&selected=f1,f2)
        (usa schema.fieldKeys() di InfluxDB)
"""
from __future__ import annotations

import asyncio
import logging

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin
from db import get_pool

log = logging.getLogger("api.data_policy")
router = APIRouter(prefix="/admin/data-policy", tags=["data-policy"])
templates = Jinja2Templates(directory="templates")

AGG_FUNCTIONS = ["mean", "min", "max", "last", "sum", "count"]
AGG_WINDOWS   = ["10s", "30s", "1m", "5m", "10m", "15m", "30m", "1h", "6h", "12h", "1d", "7d"]


# ---------------------------------------------------------------------------
# InfluxDB REST helpers
# ---------------------------------------------------------------------------

def _hdrs(request: Request) -> dict:
    return {
        "Authorization": f"Token {request.app.state.influx_token}",
        "Content-Type": "application/vnd.flux",
        "Accept": "application/csv",
    }


async def _run_flux_schema(request: Request, flux: str) -> list[str]:
    """
    Esegue una query Flux di schema e restituisce la lista dei valori _value.
    Usato per schema.measurements() e schema.fieldKeys().
    """
    url = f"{request.app.state.influx_url}/api/v2/query?org={request.app.state.influx_org}"
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(url, content=flux.encode(), headers=_hdrs(request))
        if r.status_code not in (200, 204):
            log.warning("InfluxDB schema query failed: %s %s", r.status_code, r.text[:120])
            return []
        # Parse annotated CSV — value is in column "_value"
        results = []
        val_idx = None
        for line in r.text.splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split(",")
            if "_value" in parts:         # header row
                val_idx = parts.index("_value")
                continue
            if val_idx is not None and val_idx < len(parts):
                v = parts[val_idx].strip()
                if v:
                    results.append(v)
        return sorted(set(results))
    except Exception as exc:
        log.warning("InfluxDB schema query error: %s", exc)
        return []


async def _influx_measurements(request: Request) -> list[str]:
    """Restituisce i measurement presenti in gaia_live."""
    flux = '''
import "influxdata/influxdb/schema"
schema.measurements(bucket: "gaia_live")
'''.strip()
    return await _run_flux_schema(request, flux)


async def _influx_field_keys(request: Request, measurement: str) -> list[str]:
    """Restituisce i field key del measurement dato in gaia_live."""
    flux = f'''
import "influxdata/influxdb/schema"
schema.fieldKeys(
  bucket: "gaia_live",
  predicate: (r) => r._measurement == "{measurement}",
  start: -30d
)
'''.strip()
    return await _run_flux_schema(request, flux)


async def _get_buckets(request: Request) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{request.app.state.influx_url}/api/v2/buckets",
                headers={"Authorization": f"Token {request.app.state.influx_token}"},
            )
            r.raise_for_status()
            return r.json().get("buckets", [])
    except Exception as exc:
        log.warning("InfluxDB bucket list failed: %s", exc)
        return []


async def _get_retention_days(request: Request, bucket_name: str) -> int | None:
    buckets = await _get_buckets(request)
    b = next((x for x in buckets if x["name"] == bucket_name), None)
    if not b:
        return None
    rules = b.get("retentionRules", [])
    secs = rules[0].get("everySeconds", 0) if rules else 0
    return round(secs / 86400) if secs else None


async def _set_retention(request: Request, bucket_name: str, days: int) -> bool:
    buckets = await _get_buckets(request)
    b = next((x for x in buckets if x["name"] == bucket_name), None)
    if not b:
        return False
    secs = days * 86400 if days > 0 else 0
    payload = {
        "name": bucket_name,
        "retentionRules": [{"type": "expire", "everySeconds": secs}] if secs else [],
    }
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.patch(
                f"{request.app.state.influx_url}/api/v2/buckets/{b['id']}",
                headers={"Authorization": f"Token {request.app.state.influx_token}"},
                json=payload,
            )
            r.raise_for_status()
            return True
    except Exception as exc:
        log.error("Retention update failed for %s: %s", bucket_name, exc)
        return False


# ---------------------------------------------------------------------------
# Discovery endpoints (htmx targets)
# ---------------------------------------------------------------------------

@router.get("/influx/measurements", response_class=HTMLResponse)
async def influx_measurements(request: Request, user=Depends(require_admin)):
    """
    Restituisce un <select> HTML con i measurement di gaia_live.
    Usato come hx-get dal rule form per popolare il dropdown source_measurement.
    """
    selected = request.query_params.get("selected", "")
    measurements = await _influx_measurements(request)
    # Fallback se InfluxDB non risponde
    if not measurements:
        measurements = ["navigation", "motion", "meteo", "timesync"]

    html = '<select name="source_measurement" id="meas-select" ' \
           'class="form-select font-mono" ' \
           'hx-get="/admin/data-policy/influx/fields" ' \
           'hx-target="#fields-panel" ' \
           'hx-trigger="change" ' \
           'hx-include="[name=\'source_measurement\']" required>'
    for m in measurements:
        sel = "selected" if m == selected else ""
        html += f'<option value="{m}" {sel}>{m}</option>'
    html += "</select>"
    return HTMLResponse(html)


@router.get("/influx/fields", response_class=HTMLResponse)
async def influx_fields(
    request: Request,
    user=Depends(require_admin),
    source_measurement: str = Query(default=""),
    selected: str = Query(default=""),
):
    """
    Restituisce una griglia di checkbox con i field key del measurement dato.
    selected = lista CSV dei campi già scelti (usato in edit mode).
    """
    pre = set(f.strip() for f in selected.split(",") if f.strip())
    fields = []
    if source_measurement:
        fields = await _influx_field_keys(request, source_measurement)

    if not fields:
        return HTMLResponse(
            '<p class="text-muted" style="font-size:.85rem;padding:.4rem 0">'
            '⚠ Nessun campo disponibile — selezionare prima un measurement</p>'
        )

    html = '<div class="fields-grid">'
    for f in fields:
        chk = "checked" if f in pre else ""
        html += (
            f'<label class="field-label">'
            f'<input type="checkbox" class="field-cb" value="{f}" {chk}> '
            f'<code>{f}</code></label>'
        )
    html += "</div>"
    return HTMLResponse(html)


# ---------------------------------------------------------------------------
# Main page
# ---------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
async def data_policy_index(request: Request, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as db:
        rp_rows = await db.fetch(
            "SELECT * FROM gaia.retention_policies ORDER BY bucket_name"
        )
        rules = await db.fetch(
            "SELECT * FROM gaia.summary_rules ORDER BY source_measurement, agg_window, name"
        )

    influx_retention: dict = {}
    for row in rp_rows:
        influx_retention[row["bucket_name"]] = await _get_retention_days(
            request, row["bucket_name"]
        )

    lang = get_lang(request)
    t    = make_t(lang)
    return templates.TemplateResponse("admin/data_policy/index.html", {
        "request": request, "t": t, "lang": lang, "user": user,
        "rp_rows":          [dict(r) for r in rp_rows],
        "influx_retention": influx_retention,
        "rules":            [dict(r) for r in rules],
    })


# ---------------------------------------------------------------------------
# Retention update
# ---------------------------------------------------------------------------

@router.post("/retention/{bucket_name}", response_class=RedirectResponse)
async def update_retention(
    bucket_name: str,
    request: Request,
    retention_days: int = Form(0),
    user=Depends(require_admin),
):
    if bucket_name not in {"gaia_raw", "gaia_live", "gaia_summary"}:
        raise HTTPException(400, f"Bucket sconosciuto: {bucket_name}")
    await _set_retention(request, bucket_name, retention_days)
    pool = get_pool()
    async with pool.acquire() as db:
        await db.execute(
            """UPDATE gaia.retention_policies
               SET retention_days=$1, updated_at=NOW(), updated_by=$2
               WHERE bucket_name=$3""",
            retention_days if retention_days > 0 else None,
            user["username"],
            bucket_name,
        )
    return RedirectResponse("/admin/data-policy", status_code=303)


# ---------------------------------------------------------------------------
# Summary rules — CRUD
# ---------------------------------------------------------------------------

@router.get("/rules/new", response_class=HTMLResponse)
async def new_rule_form(request: Request, user=Depends(require_admin)):
    lang = get_lang(request)
    t    = make_t(lang)
    return templates.TemplateResponse("admin/data_policy/rule_form.html", {
        "request": request, "t": t, "lang": lang, "user": user, "rule": None,
        "agg_functions": AGG_FUNCTIONS,
        "agg_windows":   AGG_WINDOWS,
    })


@router.post("/rules/new", response_class=RedirectResponse)
async def create_rule(
    request: Request,
    name:               str = Form(...),
    description:        str = Form(""),
    source_measurement: str = Form(...),
    source_fields_raw:  str = Form(...),
    source_filter:      str = Form(""),
    agg_function:       str = Form("mean"),
    agg_window:         str = Form("1m"),
    dest_measurement:   str = Form(...),
    is_active:          str = Form(""),
    user=Depends(require_admin),
):
    fields = [f.strip() for f in source_fields_raw.split(",") if f.strip()]
    if not fields:
        raise HTTPException(400, "Almeno un campo sorgente richiesto")

    pool = get_pool()
    async with pool.acquire() as db:
        try:
            await db.execute(
                """INSERT INTO gaia.summary_rules
                   (name,description,source_measurement,source_fields,source_filter,
                    agg_function,agg_window,dest_measurement,is_active)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                name.strip(), description.strip() or None,
                source_measurement, fields, source_filter.strip() or None,
                agg_function, agg_window, dest_measurement.strip(),
                is_active == "true",
            )
        except Exception as exc:
            if "unique" in str(exc).lower():
                raise HTTPException(409, f"Regola '{name}' già esistente")
            raise
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.get("/rules/{rule_id}/edit", response_class=HTMLResponse)
async def edit_rule_form(rule_id: int, request: Request, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as db:
        row = await db.fetchrow("SELECT * FROM gaia.summary_rules WHERE id=$1", rule_id)
    if not row:
        raise HTTPException(404)
    lang = get_lang(request)
    t    = make_t(lang)
    return templates.TemplateResponse("admin/data_policy/rule_form.html", {
        "request": request, "t": t, "lang": lang, "user": user, "rule": dict(row),
        "agg_functions": AGG_FUNCTIONS,
        "agg_windows":   AGG_WINDOWS,
    })


@router.post("/rules/{rule_id}/edit", response_class=RedirectResponse)
async def update_rule(
    rule_id: int,
    request: Request,
    name:               str = Form(...),
    description:        str = Form(""),
    source_measurement: str = Form(...),
    source_fields_raw:  str = Form(...),
    source_filter:      str = Form(""),
    agg_function:       str = Form("mean"),
    agg_window:         str = Form("1m"),
    dest_measurement:   str = Form(...),
    is_active:          str = Form(""),
    user=Depends(require_admin),
):
    fields = [f.strip() for f in source_fields_raw.split(",") if f.strip()]
    pool = get_pool()
    async with pool.acquire() as db:
        await db.execute(
            """UPDATE gaia.summary_rules SET
               name=$1,description=$2,source_measurement=$3,source_fields=$4,
               source_filter=$5,agg_function=$6,agg_window=$7,
               dest_measurement=$8,is_active=$9
               WHERE id=$10""",
            name.strip(), description.strip() or None,
            source_measurement, fields, source_filter.strip() or None,
            agg_function, agg_window, dest_measurement.strip(),
            is_active == "true", rule_id,
        )
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/toggle", response_class=RedirectResponse)
async def toggle_rule(rule_id: int, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as db:
        await db.execute(
            "UPDATE gaia.summary_rules SET is_active = NOT is_active WHERE id=$1",
            rule_id,
        )
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/delete", response_class=RedirectResponse)
async def delete_rule(rule_id: int, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as db:
        await db.execute("DELETE FROM gaia.summary_rules WHERE id=$1", rule_id)
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/run-now", response_class=RedirectResponse)
async def run_rule_now(rule_id: int, request: Request, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as db:
        row = await db.fetchrow("SELECT * FROM gaia.summary_rules WHERE id=$1", rule_id)
    if not row:
        raise HTTPException(404)
    from services.aggregator_runner import run_rule_once
    asyncio.create_task(run_rule_once(dict(row), request.app.state))
    return RedirectResponse("/admin/data-policy", status_code=303)
