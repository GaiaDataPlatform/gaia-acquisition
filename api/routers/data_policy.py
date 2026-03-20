"""
Router: Data Policy Manager  (/admin/data-policy)

Manages:
  - InfluxDB bucket retention policies
  - Summary rules (gaia_live → gaia_summary)
"""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin
from db import get_conn

log = logging.getLogger("api.data_policy")
router = APIRouter(prefix="/admin/data-policy", tags=["data-policy"])
templates = Jinja2Templates(directory="templates")

AGG_FUNCTIONS = ["mean", "min", "max", "last", "sum", "count"]
AGG_WINDOWS   = ["10s", "30s", "1m", "5m", "10m", "15m", "30m", "1h", "6h", "12h", "1d", "7d"]


# ---------------------------------------------------------------------------
# InfluxDB REST helpers (unchanged from PostgreSQL version)
# ---------------------------------------------------------------------------

def _hdrs(request: Request) -> dict:
    return {
        "Authorization": f"Token {request.app.state.influx_token}",
        "Content-Type":  "application/vnd.flux",
        "Accept":        "application/csv",
    }


async def _run_flux_schema(request: Request, flux: str) -> list[str]:
    url = f"{request.app.state.influx_url}/api/v2/query"
    params = {"org": request.app.state.influx_org}
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(url, headers=_hdrs(request), params=params, content=flux)
        if r.status_code not in (200, 204):
            return []
        results = []
        val_idx = None
        for line in r.text.splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split(",")
            if "_value" in parts:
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
    return await _run_flux_schema(
        request,
        'import "influxdata/influxdb/schema"\n'
        'schema.measurements(bucket: "gaia_live")',
    )


async def _influx_field_keys(request: Request, measurement: str) -> list[str]:
    return await _run_flux_schema(
        request,
        f'import "influxdata/influxdb/schema"\n'
        f'schema.fieldKeys(bucket: "gaia_live", '
        f'predicate: (r) => r._measurement == "{measurement}", start: -30d)',
    )


async def _get_retention_days(request: Request, bucket: str) -> int | None:
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{request.app.state.influx_url}/api/v2/buckets",
                headers={"Authorization": f"Token {request.app.state.influx_token}"},
            )
            r.raise_for_status()
            buckets = r.json().get("buckets", [])
        b = next((x for x in buckets if x["name"] == bucket), None)
        if not b:
            return None
        rules = b.get("retentionRules", [])
        secs  = rules[0].get("everySeconds", 0) if rules else 0
        return round(secs / 86400) if secs else None
    except Exception:
        return None


async def _set_retention(request: Request, bucket: str, days: int) -> None:
    try:
        hdrs = {"Authorization": f"Token {request.app.state.influx_token}"}
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{request.app.state.influx_url}/api/v2/buckets",
                headers=hdrs,
            )
            bucket_id = next(
                (b["id"] for b in r.json().get("buckets", []) if b["name"] == bucket),
                None,
            )
            if bucket_id:
                body = (
                    {"retentionRules": [{"type": "expire", "everySeconds": days * 86400}]}
                    if days > 0 else {"retentionRules": []}
                )
                await c.patch(
                    f"{request.app.state.influx_url}/api/v2/buckets/{bucket_id}",
                    headers=hdrs, json=body,
                )
    except Exception as exc:
        log.warning("Could not update InfluxDB retention for %s: %s", bucket, exc)


# ---------------------------------------------------------------------------
# htmx field discovery endpoints
# ---------------------------------------------------------------------------

@router.get("/influx/measurements", response_class=HTMLResponse)
async def influx_measurements(
    request: Request,
    user=Depends(require_admin),
    selected: str = Query(default=""),
):
    measurements = await _influx_measurements(request)
    if not measurements:
        measurements = ["navigation", "motion", "meteo", "timesync"]
    html = (
        '<select name="source_measurement" id="meas-select" '
        'class="form-select font-mono" '
        'hx-get="/admin/data-policy/influx/fields" '
        'hx-target="#fields-panel" '
        'hx-trigger="change" '
        'hx-include="[name=\'source_measurement\']" required>'
    )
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
    pre    = {f.strip() for f in selected.split(",") if f.strip()}
    fields = await _influx_field_keys(request, source_measurement) if source_measurement else []

    if not fields:
        return HTMLResponse(
            '<p class="text-muted" style="font-size:.85rem;padding:.4rem 0">'
            "⚠ No fields available — select a measurement first</p>"
        )
    html = '<div class="fields-grid">'
    for f in fields:
        chk  = "checked" if f in pre else ""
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
    async with get_conn() as conn:
        async with conn.execute(
            "SELECT * FROM retention_policies ORDER BY bucket_name"
        ) as cur:
            rp_rows = [dict(r) for r in await cur.fetchall()]
        async with conn.execute(
            "SELECT * FROM summary_rules ORDER BY source_measurement, agg_window, name"
        ) as cur:
            rules_raw = [dict(r) for r in await cur.fetchall()]

    rules = []
    for r in rules_raw:
        r["source_fields"] = json.loads(r["source_fields"]) if r["source_fields"] else []
        rules.append(r)

    influx_retention = {}
    for row in rp_rows:
        influx_retention[row["bucket_name"]] = await _get_retention_days(
            request, row["bucket_name"]
        )

    lang = get_lang(request)
    t    = make_t(lang)
    return templates.TemplateResponse("admin/data_policy/index.html", {
        "request": request, "t": t, "lang": lang, "user": user,
        "rp_rows":          rp_rows,
        "influx_retention": influx_retention,
        "rules":            rules,
    })


# ---------------------------------------------------------------------------
# Retention update
# ---------------------------------------------------------------------------

@router.post("/retention/{bucket_name}", response_class=RedirectResponse)
async def update_retention(
    bucket_name:    str,
    request:        Request,
    retention_days: int = Form(0),
    user=Depends(require_admin),
):
    if bucket_name not in {"gaia_raw", "gaia_live", "gaia_summary"}:
        raise HTTPException(400, f"Unknown bucket: {bucket_name}")
    await _set_retention(request, bucket_name, retention_days)
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE retention_policies "
            "SET retention_days = ?, "
            "    updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now'), "
            "    updated_by = ? "
            "WHERE bucket_name = ?",
            (retention_days if retention_days > 0 else None, user["username"], bucket_name),
        )
        await conn.commit()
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
        raise HTTPException(400, "At least one source field is required")
    async with get_conn() as conn:
        await conn.execute(
            """
            INSERT INTO summary_rules
                (name, description, source_measurement, source_fields,
                 source_filter, agg_function, agg_window, dest_measurement, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                name.strip(),
                description.strip() or None,
                source_measurement,
                json.dumps(fields),
                source_filter.strip() or None,
                agg_function,
                agg_window,
                dest_measurement.strip(),
                1 if is_active else 0,
            ),
        )
        await conn.commit()
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.get("/rules/{rule_id}/edit", response_class=HTMLResponse)
async def edit_rule_form(request: Request, rule_id: int, user=Depends(require_admin)):
    async with get_conn() as conn:
        async with conn.execute(
            "SELECT * FROM summary_rules WHERE id = ?", (rule_id,)
        ) as cur:
            row = await cur.fetchone()
    if not row:
        return RedirectResponse("/admin/data-policy", status_code=302)
    rule = dict(row)
    rule["source_fields"] = json.loads(rule["source_fields"]) if rule["source_fields"] else []
    lang = get_lang(request)
    t    = make_t(lang)
    return templates.TemplateResponse("admin/data_policy/rule_form.html", {
        "request": request, "t": t, "lang": lang, "user": user, "rule": rule,
        "agg_functions": AGG_FUNCTIONS,
        "agg_windows":   AGG_WINDOWS,
    })


@router.post("/rules/{rule_id}/edit", response_class=RedirectResponse)
async def update_rule(
    request: Request,
    rule_id: int,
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
        raise HTTPException(400, "At least one source field is required")
    async with get_conn() as conn:
        await conn.execute(
            """
            UPDATE summary_rules SET
                name = ?, description = ?, source_measurement = ?, source_fields = ?,
                source_filter = ?, agg_function = ?, agg_window = ?,
                dest_measurement = ?, is_active = ?
            WHERE id = ?
            """,
            (
                name.strip(),
                description.strip() or None,
                source_measurement,
                json.dumps(fields),
                source_filter.strip() or None,
                agg_function,
                agg_window,
                dest_measurement.strip(),
                1 if is_active else 0,
                rule_id,
            ),
        )
        await conn.commit()
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/toggle", response_class=RedirectResponse)
async def toggle_rule(rule_id: int, user=Depends(require_admin)):
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE summary_rules SET is_active = 1 - is_active WHERE id = ?",
            (rule_id,),
        )
        await conn.commit()
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/delete", response_class=RedirectResponse)
async def delete_rule(rule_id: int, user=Depends(require_admin)):
    async with get_conn() as conn:
        await conn.execute("DELETE FROM summary_rules WHERE id = ?", (rule_id,))
        await conn.commit()
    return RedirectResponse("/admin/data-policy", status_code=303)


@router.post("/rules/{rule_id}/run-now", response_class=RedirectResponse)
async def run_rule_now(rule_id: int, request: Request, user=Depends(require_admin)):
    from services.aggregator_runner import run_single_rule
    asyncio.create_task(run_single_rule(request.app.state, rule_id))
    return RedirectResponse("/admin/data-policy", status_code=303)
