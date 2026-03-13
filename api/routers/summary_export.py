"""
Router: Summary Export (/summary-export)
Esporta dati aggregati dal bucket gaia_summary, selezionando una rule configurata.
"""
from __future__ import annotations

import csv
import io
import json
import logging
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates

from auth import require_operatore
from config import settings
from db import get_pool
from i18n import get_lang, make_t

log = logging.getLogger("api.summary_export")
router = APIRouter(prefix="/summary-export", tags=["summary_export"])
templates = Jinja2Templates(directory="templates")

FORMATS = [
    ("csv",  "CSV (separatore ;)"),
    ("json", "JSON"),
]


def _influx_headers(request: Request) -> dict:
    return {
        "Authorization": f"Token {request.app.state.influx_token}",
        "Content-Type":  "application/vnd.flux",
        "Accept":        "application/csv",
    }


def _normalize_ts(ts: str) -> str:
    ts = ts.strip()
    if not ts:
        raise ValueError("Timestamp vuoto")
    for suffix in ("+00:00", "+0000", "-00:00"):
        if ts.endswith(suffix):
            ts = ts[:-len(suffix)]
            break
    if len(ts) == 16 and "T" in ts:
        ts += ":00"
    if not ts.endswith("Z"):
        ts += "Z"
    return ts


async def _flux_query(request: Request, flux: str) -> str | None:
    url = f"{request.app.state.influx_url}/api/v2/query"
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(
                url,
                headers=_influx_headers(request),
                params={"org": request.app.state.influx_org},
                content=flux.encode("utf-8"),
            )
        if r.status_code != 200:
            log.warning("Flux HTTP %s: %s", r.status_code, r.text[:300])
            return None
        return r.text
    except Exception as exc:
        log.warning("Flux exception: %s", exc)
        return None


def _parse_flux_csv(csv_text: str) -> list[dict]:
    rows: list[dict] = []
    headers: list[str] | None = None
    for line in csv_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(",")
        if headers is None:
            headers = parts
            continue
        if len(parts) >= len(headers):
            rows.append(dict(zip(headers, parts)))
    return rows


async def _get_active_rules() -> list[dict]:
    pool = get_pool()
    async with pool.acquire() as db:
        rows = await db.fetch(
            """SELECT id, name, description, source_measurement, source_fields,
                      agg_function, agg_window, dest_measurement
               FROM gaia.summary_rules
               WHERE is_active = TRUE
               ORDER BY name"""
        )
    return [dict(r) for r in rows]


# ── Routes ──────────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
async def summary_export_index(
    request: Request,
    user=Depends(require_operatore),
    error: str = Query(default=""),
):
    lang = get_lang(request)
    t    = make_t(lang)
    rules = await _get_active_rules()
    _langlocal = get_lang(request)
    _tlocal    = make_t(_langlocal)
    return templates.TemplateResponse("summary_export/index.html", {
        "request": request, "user": user,
        "rules": rules, "formats": FORMATS,
        "error": error, "t": t, "lang": lang,
    })


@router.post("/download")
async def summary_export_download(
    request: Request,
    user=Depends(require_operatore),
    rule_id: int  = Form(...),
    start:   str  = Form(...),
    end:     str  = Form(...),
    fmt:     str  = Form("csv"),
):
    lang = get_lang(request)
    t    = make_t(lang)

    # Carica la rule
    pool = get_pool()
    async with pool.acquire() as db:
        row = await db.fetchrow(
            "SELECT * FROM gaia.summary_rules WHERE id=$1 AND is_active=TRUE",
            rule_id,
        )
    if not row:
        return RedirectResponse(
            f"/summary-export?error={t('summary.no_rule_sel')}", status_code=303
        )

    rule = dict(row)

    try:
        start_n = _normalize_ts(start)
        end_n   = _normalize_ts(end)
    except ValueError as exc:
        return RedirectResponse(f"/summary-export?error={exc}", status_code=303)

    dest = rule["dest_measurement"]
    flux = f"""
from(bucket: "{settings.influxdb_bucket_raw.replace('gaia_raw', 'gaia_summary')}")
  |> range(start: {start_n}, stop: {end_n})
  |> filter(fn: (r) => r["_measurement"] == "{dest}")
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""
    # gaia_summary è un bucket separato — usa il nome corretto
    flux = f"""
from(bucket: "gaia_summary")
  |> range(start: {start_n}, stop: {end_n})
  |> filter(fn: (r) => r["_measurement"] == "{dest}")
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""

    csv_text = await _flux_query(request, flux)

    all_rows: dict[str, dict] = {}
    fields_seen: list[str] = []

    if csv_text:
        for r in _parse_flux_csv(csv_text):
            ts = r.get("_time", "").strip()
            if not ts:
                continue
            entry = all_rows.setdefault(ts, {})
            for k, v in r.items():
                if k and not k.startswith("_") and k not in (
                    "result", "table", ""
                ):
                    if k not in fields_seen:
                        fields_seen.append(k)
                    if v.strip():
                        entry[k] = v.strip()

    sorted_ts = sorted(all_rows.keys())
    ts_label  = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    filename  = f"gaia_summary_{rule['name']}_{ts_label}"

    if fmt == "json":
        data = [{"timestamp": ts, **{f: all_rows[ts].get(f) for f in fields_seen}}
                for ts in sorted_ts]
        return StreamingResponse(
            io.BytesIO(json.dumps(data, indent=2, ensure_ascii=False).encode()),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'},
        )

    buf = io.StringIO()
    w   = csv.writer(buf, delimiter=";")
    w.writerow(["timestamp"] + fields_seen)
    for ts in sorted_ts:
        w.writerow([ts] + [all_rows[ts].get(f, "") for f in fields_seen])
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )