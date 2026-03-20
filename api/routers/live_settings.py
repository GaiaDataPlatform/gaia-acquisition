"""
Router: Live Settings  (/live-settings)

Global configuration for fields shown in the navigation live bar.
Settings are stored in live_display_fields (SQLite) and are shared
by all users (system-wide configuration, not per-user).

Accessible to operator+. Only admin and chief_scientist can modify.

Endpoints:
  GET  /live-settings              — configuration page
  POST /live-settings/save         — save current selection
  GET  /live-settings/api/fields   — JSON: current config (used by the live bar)
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_operator, require_chief_scientist
from db import get_conn
from routers.dataexport import _get_field_catalog

log = logging.getLogger("api.live_settings")
router = APIRouter(prefix="/live-settings", tags=["live_settings"])
templates = Jinja2Templates(directory="templates")

MAX_FIELDS = 8


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def _get_live_fields() -> list[dict]:
    """Returns configured fields ordered by position."""
    async with get_conn() as conn:
        async with conn.execute(
            "SELECT id, position, channel, label "
            "FROM live_display_fields ORDER BY position, id"
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def _save_live_fields(channels: list[str]) -> None:
    """
    Replaces the entire configuration with the new channel list.
    Auto-generates the label from the last segment of the channel name.
    """
    async with get_conn() as conn:
        await conn.execute("DELETE FROM live_display_fields")
        for i, ch in enumerate(channels[:MAX_FIELDS]):
            label = ch.split(".")[-1].capitalize()
            await conn.execute(
                "INSERT INTO live_display_fields (position, channel, label) VALUES (?, ?, ?)",
                (i, ch, label),
            )
        await conn.commit()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("", response_class=HTMLResponse)
async def live_settings_page(request: Request, user=Depends(require_operator),
                             saved: str = ""):
    catalog          = await _get_field_catalog(request)
    current_fields   = await _get_live_fields()
    current_channels = [f["channel"] for f in current_fields]

    grouped: dict[str, dict[str, list[dict]]] = {}
    for item in catalog:
        grouped.setdefault(item["source_id"], {}).setdefault(item["sentence_type"], []).append(item)

    can_edit = user.get("role") in ("admin", "chief_scientist")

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
    request:  Request,
    user=Depends(require_chief_scientist),
    channels: list[str] = Form(default=[]),
):
    await _save_live_fields(channels)
    return RedirectResponse("/live-settings?saved=1", status_code=303)


# ---------------------------------------------------------------------------
# JSON API — consumed by the live bar in base.html
# ---------------------------------------------------------------------------

@router.get("/api/fields")
async def api_live_fields(request: Request, user=Depends(require_operator)):
    """Returns the globally configured field list."""
    fields = await _get_live_fields()
    return JSONResponse(fields)
