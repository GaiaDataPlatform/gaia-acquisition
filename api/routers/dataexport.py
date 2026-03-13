"""
Router: Data Export  (/dataexport)  — v2.2
Aggiunta: aggregazione per-canale (mean/min/max/last/sum)
"""
from __future__ import annotations

import csv
import io
import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from auth import require_operatore
from config import settings
from i18n import get_lang, make_t

log = logging.getLogger("api.dataexport")
router = APIRouter(prefix="/dataexport", tags=["dataexport"])
templates = Jinja2Templates(directory="templates")

INTERVALS = [
    ("raw", "Originale (tutti i campioni)"),
    ("10s", "10 secondi"),
    ("1m",  "1 minuto"),
    ("5m",  "5 minuti"),
    ("15m", "15 minuti"),
    ("1h",  "1 ora"),
    ("6h",  "6 ore"),
    ("1d",  "1 giorno"),
]
FORMATS = [
    ("csv",  "CSV (separatore ;)"),
    ("json", "JSON"),
]
AGG_FUNCTIONS = ["mean", "min", "max", "last", "sum"]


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


def _influx_headers(request: Request) -> dict:
    return {
        "Authorization": f"Token {request.app.state.influx_token}",
        "Content-Type":  "application/vnd.flux",
        "Accept":        "application/csv",
    }


async def _flux_query(request: Request, flux: str) -> dict | None:
    url    = f"{request.app.state.influx_url}/api/v2/query"
    params = {"org": request.app.state.influx_org}
    try:
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(url, headers=_influx_headers(request),
                             params=params, content=flux.encode("utf-8"))
        if r.status_code != 200:
            log.warning("Flux HTTP %s — %s", r.status_code, r.text[:400])
            return None
        return {"csv": r.text}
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


def _parse_flux_values(csv_text: str) -> list[str]:
    skip = {"", "_value", "result", "table", "_start", "_stop", "_measurement",
            "_field", "sentence_type", "source_id"}
    values = []
    for row in _parse_flux_csv(csv_text):
        v = row.get("_value", "").strip()
        if v and v not in skip:
            values.append(v)
    return list(set(values))


def _interval_to_flux(interval: str) -> str | None:
    return {"10s":"10s","1m":"1m","5m":"5m","15m":"15m","1h":"1h","6h":"6h","1d":"1d"}.get(interval)


async def _get_field_catalog(request: Request) -> list[dict]:
    bucket = settings.influxdb_bucket_live

    r = await _flux_query(request, f"""
import "influxdata/influxdb/schema"
schema.tagValues(bucket: "{bucket}", tag: "source_id", start: -90d)
""")
    if not r:
        return []
    source_ids = _parse_flux_values(r["csv"])
    if not source_ids:
        return []

    catalog: list[dict] = []
    seen:    set[str]   = set()

    for source_id in source_ids:
        r2 = await _flux_query(request, f"""
from(bucket: "{bucket}")
  |> range(start: -90d)
  |> filter(fn: (r) => r["source_id"] == "{source_id}")
  |> keep(columns: ["_measurement", "_field", "sentence_type"])
  |> distinct(column: "_field")
  |> limit(n: 1000)
""")
        if not r2:
            continue
        for row in _parse_flux_csv(r2["csv"]):
            measurement   = row.get("_measurement", "").strip()
            sentence_type = row.get("sentence_type", "").strip()
            field         = (row.get("_field") or row.get("_value") or "").strip()
            if not field or field.startswith("_"):
                continue
            channel = f"{source_id}.{sentence_type}.{field}"
            if channel in seen:
                continue
            seen.add(channel)
            catalog.append({"source_id": source_id, "sentence_type": sentence_type,
                            "field": field, "channel": channel, "measurement": measurement})

    return sorted(catalog, key=lambda x: (x["source_id"], x["sentence_type"], x["field"]))


# ── Routes ───────────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
async def dataexport_index(request: Request, user=Depends(require_operatore),
                           error: str = Query(default="")):
    lang = get_lang(request)
    t    = make_t(lang)
    _langlocal = get_lang(request)
    _tlocal    = make_t(_langlocal)
    return templates.TemplateResponse("dataexport/index.html", {
        "request": request, "user": user,
        "intervals": INTERVALS, "formats": FORMATS,
        "error": error, "t": t, "lang": lang,
    })


@router.get("/parameters", response_class=HTMLResponse)
async def dataexport_parameters(
    request: Request, user=Depends(require_operatore),
    start: str = Query(default=""), end: str = Query(default=""),
    interval: str = Query(default="1m"), fmt: str = Query(default="csv"),
    error: str = Query(default=""),
):
    lang = get_lang(request)
    t    = make_t(lang)
    try:
        start_n = _normalize_ts(start) if start else ""
        end_n   = _normalize_ts(end)   if end   else ""
    except ValueError:
        start_n = end_n = ""

    if not start_n or not end_n:
        _langlocal = get_lang(request)
        _tlocal    = make_t(_langlocal)
        return templates.TemplateResponse("dataexport/index.html", {
            "request": request, "user": user,
            "intervals": INTERVALS, "formats": FORMATS,
            "error": t("period.required"), "t": t, "lang": lang,
        })

    catalog = await _get_field_catalog(request)
    grouped: dict[str, dict[str, list[dict]]] = {}
    for item in catalog:
        grouped.setdefault(item["source_id"], {}).setdefault(item["sentence_type"], []).append(item)

    return templates.TemplateResponse("dataexport/parameters.html", {
        "request": request, "user": user,
        "grouped": grouped, "start": start_n, "end": end_n,
        "interval": interval, "fmt": fmt,
        "intervals": INTERVALS, "formats": FORMATS,
        "agg_functions": AGG_FUNCTIONS,
        "error": error, "t": t, "lang": lang,
    })


@router.get("/api/check-data", response_class=HTMLResponse)
async def check_data_availability(
    request: Request, user=Depends(require_operatore),
    channel: str = Query(...), start: str = Query(...), end: str = Query(...),
):
    parts = channel.split(".", 2)
    if len(parts) != 3:
        return HTMLResponse(_dot_badge(False))
    source_id, sentence_type, field = parts
    try:
        start_n = _normalize_ts(start)
        end_n   = _normalize_ts(end)
    except ValueError:
        return HTMLResponse(_dot_badge(False))

    flux = f"""
from(bucket: "{settings.influxdb_bucket_live}")
  |> range(start: {start_n}, stop: {end_n})
  |> filter(fn: (r) => r["source_id"] == "{source_id}")
  |> filter(fn: (r) => r["sentence_type"] == "{sentence_type}")
  |> filter(fn: (r) => r["_field"] == "{field}")
  |> first()
"""
    result   = await _flux_query(request, flux)
    has_data = bool(result and [r for r in _parse_flux_csv(result["csv"]) if r.get("_value")])
    return HTMLResponse(_dot_badge(has_data))


def _dot_badge(ok: bool) -> str:
    if ok:
        return '<span class="data-dot data-dot-ok" title="Dati presenti nel periodo"></span>'
    return '<span class="data-dot data-dot-empty" title="Nessun dato nel periodo"></span>'


@router.post("/download")
async def dataexport_download(
    request: Request, user=Depends(require_operatore),
    start:    str        = Form(...),
    end:      str        = Form(...),
    interval: str        = Form("1m"),
    fmt:      str        = Form("csv"),
    channels: list[str]  = Form(default=[]),
):
    lang = get_lang(request)
    t    = make_t(lang)

    if not channels:
        return RedirectResponse(
            f"/dataexport/parameters?start={start}&end={end}"
            f"&interval={interval}&fmt={fmt}&error=no_channels", status_code=303)

    try:
        start_n = _normalize_ts(start)
        end_n   = _normalize_ts(end)
    except ValueError as exc:
        return RedirectResponse(f"/dataexport?error={exc}", status_code=303)

    # Legge la funzione di aggregazione per ogni canale dal form
    form_data = await request.form()
    agg_map: dict[str, str] = {}
    for ch in channels:
        form_key     = "agg__" + ch.replace(".", "__")
        agg_fn       = str(form_data.get(form_key, "mean"))
        agg_map[ch]  = agg_fn if agg_fn in AGG_FUNCTIONS else "mean"

    catalog   = await _get_field_catalog(request)
    cat_index = {item["channel"]: item for item in catalog}

    # Raggruppa per (source_id, sentence_type, agg_fn) — permette aggregazioni diverse
    group: dict[tuple[str, str, str], list[str]] = {}
    for ch in channels:
        info = cat_index.get(ch)
        if not info:
            parts = ch.split(".", 2)
            if len(parts) == 3:
                info = {"source_id": parts[0], "sentence_type": parts[1], "field": parts[2]}
        if info:
            agg_fn = agg_map.get(ch, "mean")
            key    = (info["source_id"], info["sentence_type"], agg_fn)
            group.setdefault(key, []).append(info["field"])

    flux_dur  = _interval_to_flux(interval)
    all_rows: dict[str, dict[str, str]] = {}

    for (source_id, sentence_type, agg_fn), fields in group.items():
        ff = " or ".join(f'r["_field"] == "{f}"' for f in fields)
        if flux_dur:
            flux = f"""
from(bucket: "{settings.influxdb_bucket_live}")
  |> range(start: {start_n}, stop: {end_n})
  |> filter(fn: (r) => r["source_id"] == "{source_id}")
  |> filter(fn: (r) => r["sentence_type"] == "{sentence_type}")
  |> filter(fn: (r) => {ff})
  |> aggregateWindow(every: {flux_dur}, fn: {agg_fn}, createEmpty: false)
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""
        else:
            flux = f"""
from(bucket: "{settings.influxdb_bucket_live}")
  |> range(start: {start_n}, stop: {end_n})
  |> filter(fn: (r) => r["source_id"] == "{source_id}")
  |> filter(fn: (r) => r["sentence_type"] == "{sentence_type}")
  |> filter(fn: (r) => {ff})
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""
        result = await _flux_query(request, flux)
        if not result:
            continue
        for row in _parse_flux_csv(result["csv"]):
            ts = row.get("_time", "").strip()
            if not ts:
                continue
            entry = all_rows.setdefault(ts, {})
            for f in fields:
                val = row.get(f, "").strip()
                if val:
                    entry[f"{source_id}.{sentence_type}.{f}"] = val

    sorted_ts = sorted(all_rows.keys())
    ts_label  = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    filename  = f"gaia_export_{ts_label}"

    if fmt == "json":
        data = [{"timestamp": ts, **{h: all_rows[ts].get(h) for h in channels}}
                for ts in sorted_ts]
        return StreamingResponse(
            io.BytesIO(json.dumps(data, indent=2).encode()),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'})

    buf = io.StringIO()
    w   = csv.writer(buf, delimiter=";")
    w.writerow(["timestamp"] + list(channels))
    for ts in sorted_ts:
        w.writerow([ts] + [all_rows[ts].get(h, "") for h in channels])
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'})


@router.get("/api/catalog")
async def api_catalog(request: Request, user=Depends(require_operatore)):
    catalog = await _get_field_catalog(request)
    return JSONResponse(catalog)


@router.get("/api/live-value")
async def api_live_value(
    request: Request,
    user=Depends(require_operatore),
    channel: str = Query(...),
):
    parts = channel.split(".", 2)
    if len(parts) != 3:
        return JSONResponse({"value": None, "error": "invalid channel"})

    source_id, sentence_type, field = parts

    flux = f"""
from(bucket: "{settings.influxdb_bucket_live}")
  |> range(start: -5m)
  |> filter(fn: (r) => r["source_id"] == "{source_id}")
  |> filter(fn: (r) => r["sentence_type"] == "{sentence_type}")
  |> filter(fn: (r) => r["_field"] == "{field}")
  |> last()
"""
    result = await _flux_query(request, flux)
    if not result:
        return JSONResponse({"value": None})

    for row in _parse_flux_csv(result["csv"]):
        v = row.get("_value", "").strip()
        if v:
            return JSONResponse({"value": v, "channel": channel})

    return JSONResponse({"value": None})