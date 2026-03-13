"""
Router: Live Settings  (/live-settings)

Pagina di configurazione globale dei campi mostrati nella live bar.
I settings sono salvati in gaia.live_display_fields (PostgreSQL) e sono
condivisi da tutti gli utenti (configurazione di sistema, non per-utente).

Accessibile a operatore+. Solo admin e capo_missione possono modificare.

Endpoint:
  GET  /live-settings              — pagina di configurazione
  POST /live-settings/save         — salva la selezione corrente
  GET  /live-settings/api/fields   — JSON: configurazione attuale (usato dalla live bar)
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_operatore, require_capo_missione
from db import get_pool
from routers.dataexport import _get_field_catalog

log = logging.getLogger("api.live_settings")
router = APIRouter(prefix="/live-settings", tags=["live_settings"])
templates = Jinja2Templates(directory="templates")

MAX_FIELDS = 8


# ---------------------------------------------------------------------------
# Helpers DB
# ---------------------------------------------------------------------------

async def _get_live_fields() -> list[dict]:
    """Restituisce i campi configurati, ordinati per position."""
    pool = get_pool()
    async with pool.acquire() as db:
        rows = await db.fetch(
            "SELECT id, position, channel, label "
            "FROM gaia.live_display_fields ORDER BY position, id"
        )
    return [dict(r) for r in rows]


async def _save_live_fields(channels: list[str]) -> None:
    """
    Sostituisce l'intera configurazione con la nuova lista di channel.
    Genera automaticamente la label dal nome del campo (ultimo segmento,
    prima lettera maiuscola).
    """
    pool = get_pool()
    async with pool.acquire() as db:
        async with db.transaction():
            await db.execute("DELETE FROM gaia.live_display_fields")
            for i, ch in enumerate(channels[:MAX_FIELDS]):
                label = ch.split(".")[-1].capitalize()
                await db.execute(
                    """INSERT INTO gaia.live_display_fields
                       (position, channel, label)
                       VALUES ($1, $2, $3)""",
                    i, ch, label,
                )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
async def live_settings_page(request: Request, user=Depends(require_operatore),
                             saved: str = ""):
    catalog       = await _get_field_catalog(request)
    current_fields = await _get_live_fields()
    current_channels = [f["channel"] for f in current_fields]

    # Raggruppa il catalogo: source → sentence → [item]
    grouped: dict[str, dict[str, list[dict]]] = {}
    for item in catalog:
        grouped.setdefault(item["source_id"], {}).setdefault(item["sentence_type"], []).append(item)

    can_edit = user.get("role") in ("admin", "capo_missione")

    _langlocal = get_lang(request)
    _tlocal    = make_t(_langlocal)
    return templates.TemplateResponse("live_settings/index.html", {
        "request":          request, "t": _tlocal, "lang": _langlocal,
        "user":             user,
        "grouped":          grouped,
        "current_channels": current_channels,
        "current_fields":   current_fields,
        "max_fields":       MAX_FIELDS,
        "can_edit":         can_edit,
        "saved":            saved,
    })


@router.post("/save")
async def live_settings_save(
    request: Request,
    user=Depends(require_capo_missione),
    channels: list[str] = Form(default=[]),
):
    await _save_live_fields(channels)
    return RedirectResponse("/live-settings?saved=1", status_code=303)


# ---------------------------------------------------------------------------
# API JSON — usata dalla live bar in base.html
# ---------------------------------------------------------------------------

@router.get("/api/fields")
async def api_live_fields(request: Request, user=Depends(require_operatore)):
    """
    Restituisce la lista dei campi configurati globalmente.
    Usato da base.html per popolare la live bar senza localStorage.
    """
    fields = await _get_live_fields()
    return JSONResponse(fields)