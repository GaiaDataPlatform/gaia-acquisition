"""
routers/api_live.py — REST API per accesso machine-to-machine ai dati di gaia_live

Consumato da gaia-metadata (stesso host, rete interna).
Nessuna autenticazione — entrambi gli stack sulla stessa VM.

Convenzione: {measurement}.{source_id}.{sentence_type}.{field}
    es. navigation.Seapath.GPGGA.lon

Endpoint:

    GET /api/v1/live/{measurement}/{source}/{sentence}/{field}
        Ultimo valore di un singolo campo.
        Risposta: { measurement, source, sentence, field, value, time }

    GET /api/v1/live/{measurement}/{source}/{sentence}
        Ultimo valore di tutti i campi per una coppia source + sentence.
        Risposta: { measurement, source, sentence, fields: { field: {value, time} } }

    GET /api/v1/live/{measurement}/{source}
        Ultimo valore di tutti i campi per una sorgente, raggruppati per sentence_type.
        Risposta: { measurement, source, sentences: { sentence: { field: {value, time} } } }
"""
from __future__ import annotations

import csv as csvlib
import io
import logging
import re

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.requests import Request
from fastapi.responses import JSONResponse

log = logging.getLogger("api.live")
router = APIRouter(prefix="/api/v1", tags=["live-api"])

# Caratteri ammessi nei path parameter — previene Flux injection
_SAFE_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def _validate(*names: str) -> None:
    for n in names:
        if not _SAFE_RE.match(n):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid identifier {n!r} — only [A-Za-z0-9_] allowed",
            )


async def _flux(request: Request, query: str) -> tuple[int, str]:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(
                f"{request.app.state.influx_url}/api/v2/query",
                headers={
                    "Authorization": f"Token {request.app.state.influx_token}",
                    "Content-Type":  "application/vnd.flux",
                    "Accept":        "application/csv",
                },
                params={"org": request.app.state.influx_org},
                content=query.encode(),
            )
        return r.status_code, r.text
    except Exception as exc:
        log.warning("InfluxDB connection error: %s", exc)
        return -1, str(exc)


def _first_value(csv_text: str) -> tuple[str | None, str | None]:
    reader = csvlib.DictReader(
        (line for line in io.StringIO(csv_text) if not line.startswith("#"))
    )
    for row in reader:
        t = row.get("_time")
        v = row.get("_value")
        if v is not None:
            return t, v
    return None, None


def _to_number(val: str) -> float | int | str:
    try:
        f = float(val)
        return int(f) if f == int(f) else f
    except (ValueError, TypeError):
        return val


# ── Endpoint: singolo campo ────────────────────────────────────────────────

@router.get("/live/{measurement}/{source}/{sentence}/{field}")
async def last_field(
    measurement: str,
    source: str,
    sentence: str,
    field: str,
    request: Request,
) -> JSONResponse:
    """Ultimo valore di un singolo campo."""
    _validate(measurement, source, sentence, field)

    flux = f"""
from(bucket: "gaia_live")
  |> range(start: -24h)
  |> filter(fn: (r) => r["_measurement"] == "{measurement}")
  |> filter(fn: (r) => r["source_id"] == "{source}")
  |> filter(fn: (r) => r["sentence_type"] == "{sentence}")
  |> filter(fn: (r) => r["_field"] == "{field}")
  |> last()
  |> keep(columns: ["_time", "_value"])
"""
    status, body = await _flux(request, flux)

    if status != 200:
        raise HTTPException(status_code=502, detail=f"InfluxDB error: {body[:200]}")

    time_val, raw_val = _first_value(body)

    if raw_val is None:
        raise HTTPException(
            status_code=404,
            detail=f"No data found for '{measurement}.{source}.{sentence}.{field}' in the last 24h in gaia_live",
        )

    return JSONResponse({
        "measurement": measurement,
        "source":      source,
        "sentence":    sentence,
        "field":       field,
        "value":       _to_number(raw_val),
        "time":        time_val,
    })


# ── Endpoint: tutti i campi di una sentence ───────────────────────────────

@router.get("/live/{measurement}/{source}/{sentence}")
async def last_sentence(
    measurement: str,
    source: str,
    sentence: str,
    request: Request,
) -> JSONResponse:
    """Ultimo valore di tutti i campi per measurement + source + sentence."""
    _validate(measurement, source, sentence)

    flux = f"""
from(bucket: "gaia_live")
  |> range(start: -24h)
  |> filter(fn: (r) =>
      r._measurement == "{measurement}" and
      r.source_id == "{source}" and
      r.sentence_type == "{sentence}"
  )
  |> group(columns: ["_field"])
  |> last()
  |> keep(columns: ["_field", "_value", "_time"])
"""
    status, body = await _flux(request, flux)

    if status != 200:
        raise HTTPException(status_code=502, detail="InfluxDB query failed")

    reader = csvlib.DictReader(
        (line for line in io.StringIO(body) if not line.startswith("#"))
    )

    fields: dict = {}
    for row in reader:
        f = row.get("_field", "")
        v = row.get("_value", "")
        t = row.get("_time")
        if f:
            fields[f] = {"value": _to_number(v), "time": t}

    if not fields:
        raise HTTPException(
            status_code=404,
            detail=f"No data found for '{measurement}.{source}.{sentence}' in the last 24h",
        )

    return JSONResponse({
        "measurement": measurement,
        "source":      source,
        "sentence":    sentence,
        "fields":      fields,
    })


# ── Endpoint: tutti i campi di una sorgente ───────────────────────────────

@router.get("/live/{measurement}/{source}")
async def last_source(
    measurement: str,
    source: str,
    request: Request,
) -> JSONResponse:
    """Ultimo valore di tutti i campi per measurement + source, raggruppati per sentence_type."""
    _validate(measurement, source)

    flux = f"""
from(bucket: "gaia_live")
  |> range(start: -24h)
  |> filter(fn: (r) =>
      r._measurement == "{measurement}" and
      r.source_id == "{source}"
  )
  |> group(columns: ["sentence_type", "_field"])
  |> last()
  |> keep(columns: ["sentence_type", "_field", "_value", "_time"])
"""
    status, body = await _flux(request, flux)

    if status != 200:
        raise HTTPException(status_code=502, detail="InfluxDB query failed")

    reader = csvlib.DictReader(
        (line for line in io.StringIO(body) if not line.startswith("#"))
    )

    sentences: dict = {}
    for row in reader:
        s = row.get("sentence_type", "")
        f = row.get("_field", "")
        v = row.get("_value", "")
        t = row.get("_time")
        if s and f:
            sentences.setdefault(s, {})
            sentences[s][f] = {"value": _to_number(v), "time": t}

    if not sentences:
        raise HTTPException(
            status_code=404,
            detail=f"No data found for '{measurement}.{source}' in the last 24h",
        )

    return JSONResponse({
        "measurement": measurement,
        "source":      source,
        "sentences":   sentences,
    })
