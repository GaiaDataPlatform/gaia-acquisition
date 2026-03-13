"""
Router: InfluxDB Inspect  (/influx/inspect)
Returns an HTML fragment (htmx target) with the last 10 records for a datasource,
queried directly from InfluxDB via the Flux query API.

Two main endpoints:
  GET /influx/inspect/{ds_name}/raw    — last 10 records from gaia_raw
  GET /influx/inspect/{ds_name}/parsed — last 10 pivoted records from gaia_live

Debug endpoint (returns raw CSV + parse trace as plain text):
  GET /influx/inspect/{ds_name}/debug?bucket=raw|live
"""
from __future__ import annotations

import csv as csvlib
import io
import logging

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from auth import require_operatore
from config import settings

log = logging.getLogger("api.influx_inspect")
router = APIRouter(prefix="/influx/inspect", tags=["influx_inspect"])
templates = Jinja2Templates(directory="templates")

# Columns that are internal InfluxDB bookkeeping and add no value in the preview
_SKIP_COLS = {"result", "table", "", "_start", "_stop"}


# ── InfluxDB HTTP helpers ─────────────────────────────────────────────────

def _flux_headers(request: Request) -> dict:
    """Standard InfluxDB Flux API authentication and content-type headers."""
    return {
        "Authorization": f"Token {request.app.state.influx_token}",
        "Content-Type": "application/vnd.flux",
        "Accept": "application/csv",
    }


async def _run_flux(request: Request, flux: str) -> tuple[int, str]:
    """
    Execute a Flux query and return (http_status_code, response_body).
    Returns (-1, error_message) on connection failure.
    """
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(
                f"{request.app.state.influx_url}/api/v2/query",
                headers=_flux_headers(request),
                params={"org": request.app.state.influx_org},
                content=flux.encode("utf-8"),
            )
        return r.status_code, r.text
    except Exception as exc:
        log.warning("influx_inspect connection error: %s", exc)
        return -1, str(exc)


# ── CSV parser ────────────────────────────────────────────────────────────

def _parse_flux_csv(csv_text: str) -> tuple[list[str], list[list[str]]]:
    """
    Parse InfluxDB annotated CSV into (column_names, data_rows).

    InfluxDB quirks handled here:

    1. QUOTED VALUES — raw NMEA sentences contain commas (e.g. $GPGGA,123519,...).
       InfluxDB wraps such values in double-quotes in the CSV.  We use csv.reader
       (not str.split) so quoted commas are treated as part of the value.

    2. MULTI-TABLE BLOCKS — InfluxDB emits one "table block" per field/tag series,
       each preceded by #group/#datatype/#default annotation rows and its own header.
       Each block's value column is named after the field (e.g. "rate_of_turn",
       "heading_true") rather than the generic "_value".
       We REBUILD keep_indices on every header row so the correct column positions
       are used for each block, then map every block's rows into a unified schema
       (all_columns = union of all columns seen across all blocks).

    3. _start / _stop — window boundary timestamps repeated identically on every
       row; they are in _SKIP_COLS and omitted from the output.
    """
    # Two-pass approach:
    # Pass 1: collect all unique column names (preserving first-seen order)
    # Pass 2: extract values using per-block keep_indices

    reader_text = csv_text  # keep original for pass 2

    # --- Pass 1: discover the union of all column names ---
    all_cols_ordered: list[str] = []
    seen_cols: set[str] = set()

    for row in csvlib.reader(io.StringIO(reader_text)):
        if not row or row[0].startswith("#"):
            continue
        if len(row) > 1 and row[1] == "result":
            # This is a header row — collect new columns
            for h in row:
                if h not in _SKIP_COLS and h not in seen_cols:
                    all_cols_ordered.append(h)
                    seen_cols.add(h)

    if not all_cols_ordered:
        return [], []

    # --- Pass 2: extract data rows, mapping each block to the unified schema ---
    col_index = {c: i for i, c in enumerate(all_cols_ordered)}
    rows: list[list[str]] = []

    current_map: list[tuple[int, int]] = []  # list of (csv_col_idx, output_col_idx)

    for row in csvlib.reader(io.StringIO(reader_text)):
        if not row or row[0].startswith("#"):
            continue

        if len(row) > 1 and row[1] == "result":
            # Header row: build mapping from csv column position → output column index
            current_map = []
            for csv_i, h in enumerate(row):
                if h in col_index:
                    current_map.append((csv_i, col_index[h]))
            continue

        if not current_map:
            continue  # data row before any header seen (shouldn't happen)

        out_row = [""] * len(all_cols_ordered)
        for csv_i, out_i in current_map:
            if csv_i < len(row):
                out_row[out_i] = row[csv_i]
        rows.append(out_row)

    return all_cols_ordered, rows


# ── Endpoints ─────────────────────────────────────────────────────────────

@router.get("/{ds_name}/raw", response_class=HTMLResponse)
async def inspect_raw(
    ds_name: str,
    request: Request,
    user=Depends(require_operatore),
):
    """
    Show the last 10 raw records for this datasource from gaia_raw.

    We use keep() in Flux to select a fixed set of columns before tail().
    This ensures every series block in the annotated CSV has the same
    schema: _time, sentence_type, _field, _value.
    Without keep(), each block's value column is named after its field
    (e.g. "rate_of_turn"), which confuses any multi-block parser.
    """
    flux = f"""
from(bucket: "{settings.influxdb_bucket_raw}")
  |> range(start: -24h)
  |> filter(fn: (r) => r["source_id"] == "{ds_name}")
  |> keep(columns: ["_time", "sentence_type", "_field", "_value"])
  |> tail(n: 10)
"""
    status, body = await _run_flux(request, flux)
    log.warning("inspect_raw  ds=%s http=%s parsed_body_start=%r",
                ds_name, status, body[:200])

    if status != 200:
        return templates.TemplateResponse(
            "datasources/influx_panel.html",
            {"request": request,
             "error": f"InfluxDB HTTP {status}: {body[:120]}",
             "rows": [], "columns": []},
        )

    columns, rows = _parse_flux_csv(body)
    log.warning("inspect_raw  parse → %d columns %d rows", len(columns), len(rows))
    return templates.TemplateResponse(
        "datasources/influx_panel.html",
        {"request": request, "error": None, "columns": columns, "rows": rows},
    )


@router.get("/{ds_name}/parsed", response_class=HTMLResponse)
async def inspect_parsed(
    ds_name: str,
    request: Request,
    user=Depends(require_operatore),
):
    """
    Show the last 10 parsed records from gaia_live, pivoted so that
    each field becomes its own column (wide format).
    pivot() merges all fields sharing the same _time into one row,
    making the output much more readable than the raw long format.
    """
    flux = f"""
from(bucket: "{settings.influxdb_bucket_live}")
  |> range(start: -24h)
  |> filter(fn: (r) => r["source_id"] == "{ds_name}")
  |> tail(n: 10)
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""
    status, body = await _run_flux(request, flux)
    log.warning("inspect_parsed ds=%s http=%s parsed_body_start=%r",
                ds_name, status, body[:200])

    if status != 200:
        return templates.TemplateResponse(
            "datasources/influx_panel.html",
            {"request": request,
             "error": f"InfluxDB HTTP {status}: {body[:120]}",
             "rows": [], "columns": []},
        )

    columns, rows = _parse_flux_csv(body)
    log.warning("inspect_parsed parse → %d columns %d rows", len(columns), len(rows))
    return templates.TemplateResponse(
        "datasources/influx_panel.html",
        {"request": request, "error": None, "columns": columns, "rows": rows},
    )


@router.get("/{ds_name}/debug", response_class=PlainTextResponse)
async def inspect_debug(
    ds_name: str,
    request: Request,
    user=Depends(require_operatore),
    bucket: str = Query(default="raw", description="'raw' or 'live'"),
):
    """
    Debug endpoint: returns the raw InfluxDB CSV + parse trace as plain text.
    Useful for diagnosing column mapping issues without looking at logs.

    Usage (browser or curl):
        http://<host>:8080/influx/inspect/Seapath/debug?bucket=raw
        http://<host>:8080/influx/inspect/Seapath/debug?bucket=live
    """
    bucket_name = (settings.influxdb_bucket_raw if bucket == "raw"
                   else settings.influxdb_bucket_live)

    if bucket == "live":
        flux = f"""
from(bucket: "{bucket_name}")
  |> range(start: -24h)
  |> filter(fn: (r) => r["source_id"] == "{ds_name}")
  |> tail(n: 3)
  |> pivot(rowKey:["_time"], columnKey:["_field"], valueColumn:"_value")
"""
    else:
        flux = f"""
from(bucket: "{bucket_name}")
  |> range(start: -24h)
  |> filter(fn: (r) => r["source_id"] == "{ds_name}")
  |> keep(columns: ["_time", "sentence_type", "_field", "_value"])
  |> tail(n: 3)
"""

    status, body = await _run_flux(request, flux)
    columns, rows = _parse_flux_csv(body) if status == 200 else ([], [])

    lines = [
        "=== influx_inspect DEBUG ===",
        f"datasource  : {ds_name}",
        f"bucket      : {bucket_name}",
        f"http_status : {status}",
        f"body_length : {len(body)} chars",
        "",
        "--- RAW CSV (first 3000 chars) ---",
        body[:3000],
        "",
        "--- PARSE RESULT ---",
        f"columns ({len(columns)}): {columns}",
        f"rows    ({len(rows)}):",
    ]
    for i, row in enumerate(rows):
        lines.append(f"  row {i}: {row}")

    return "\n".join(lines)
