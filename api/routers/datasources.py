"""
Datasources router — list, create, edit, toggle active/inactive.

Changes to datasource configuration are picked up by the ingestor
on its next poll cycle (~30s). The ingestor writes back runtime_status,
last_seen_at and last_error so the UI always shows live state.
"""
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin, require_operator
from db import get_conn

router = APIRouter(prefix="/datasources")
templates = Jinja2Templates(directory="templates")


def _parse_row(r: dict) -> dict:
    """
    Convert last_seen_at from SQLite TEXT (ISO-8601) to a datetime object
    so Jinja2 templates can call .strftime() on it — matching PostgreSQL behaviour.
    """
    raw = r.get("last_seen_at")
    if raw:
        try:
            r["last_seen_at"] = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            r["last_seen_at"] = None
    return r

_LIST_COLS = (
    "id, name, description, protocol, host, port, parser_hint, is_active, notes, "
    "runtime_status, last_seen_at, last_error, msg_count_total, created_at"
)
_ROW_COLS = (
    "id, name, description, protocol, host, port, parser_hint, is_active, notes, "
    "runtime_status, last_seen_at, last_error, msg_count_total"
)


def _ctx(request: Request, **kw) -> dict:
    lang = get_lang(request)
    return {"request": request, "t": make_t(lang), "lang": lang, **kw}


# ── List ──────────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
async def datasources_list(request: Request, user=Depends(require_operator)):
    async with get_conn() as conn:
        async with conn.execute(
            f"SELECT {_LIST_COLS} FROM datasources ORDER BY name"
        ) as cur:
            rows = [_parse_row(dict(r)) for r in await cur.fetchall()]
    return templates.TemplateResponse(
        "datasources/list.html",
        _ctx(request, user=user, datasources=rows),
    )


# ── Create ────────────────────────────────────────────────────────────────

@router.get("/new", response_class=HTMLResponse)
async def datasource_new(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse(
        "datasources/form.html",
        _ctx(request, user=user, ds=None, error=None),
    )


@router.post("/new")
async def datasource_create(
    request: Request,
    user=Depends(require_admin),
    name:        str = Form(...),
    description: str = Form(""),
    protocol:    str = Form("udp_broadcast"),
    host:        str = Form(...),
    port:        int = Form(...),
    parser_hint: str = Form(""),
    notes:       str = Form(""),
):
    new_id = str(uuid.uuid4())
    try:
        async with get_conn() as conn:
            await conn.execute(
                "INSERT INTO datasources "
                "  (id, name, description, protocol, host, port, parser_hint, notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (new_id, name, description or None, protocol, host, port,
                 parser_hint or None, notes or None),
            )
            await conn.commit()
    except Exception as exc:
        return templates.TemplateResponse(
            "datasources/form.html",
            _ctx(request, user=user, ds=None, error=str(exc)),
            status_code=400,
        )
    return RedirectResponse("/datasources", status_code=302)


# ── Edit ──────────────────────────────────────────────────────────────────

@router.get("/{ds_id}/edit", response_class=HTMLResponse)
async def datasource_edit(request: Request, ds_id: str, user=Depends(require_admin)):
    async with get_conn() as conn:
        async with conn.execute(
            f"SELECT {_ROW_COLS} FROM datasources WHERE id = ?", (ds_id,)
        ) as cur:
            row = await cur.fetchone()
    if not row:
        return RedirectResponse("/datasources", status_code=302)
    return templates.TemplateResponse(
        "datasources/form.html",
        _ctx(request, user=user, ds=_parse_row(dict(row)), error=None),
    )


@router.post("/{ds_id}/edit")
async def datasource_update(
    request: Request,
    ds_id:       str,
    user=Depends(require_admin),
    name:        str = Form(...),
    description: str = Form(""),
    protocol:    str = Form("udp_broadcast"),
    host:        str = Form(...),
    port:        int = Form(...),
    parser_hint: str = Form(""),
    notes:       str = Form(""),
):
    async with get_conn() as conn:
        await conn.execute(
            """
            UPDATE datasources SET
                name = ?, description = ?, protocol = ?, host = ?, port = ?,
                parser_hint = ?, notes = ?,
                runtime_status = 'unknown', last_error = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')
            WHERE id = ?
            """,
            (name, description or None, protocol, host, port,
             parser_hint or None, notes or None, ds_id),
        )
        await conn.commit()
    return RedirectResponse("/datasources", status_code=302)


# ── Toggle active/inactive ────────────────────────────────────────────────

@router.post("/{ds_id}/toggle")
async def datasource_toggle(request: Request, ds_id: str, user=Depends(require_admin)):
    """
    Toggle is_active for a datasource.
    Resets runtime_status to 'unknown' so the ingestor re-evaluates.
    Returns an updated HTML row fragment when called via htmx.
    """
    async with get_conn() as conn:
        await conn.execute(
            """
            UPDATE datasources SET
                is_active = 1 - is_active,
                runtime_status = 'unknown',
                last_error = NULL,
                updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')
            WHERE id = ?
            """,
            (ds_id,),
        )
        await conn.commit()
        async with conn.execute(
            f"SELECT {_ROW_COLS} FROM datasources WHERE id = ?", (ds_id,)
        ) as cur:
            row = await cur.fetchone()

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            "datasources/row.html",
            _ctx(request, user=user, ds=_parse_row(dict(row))),
        )
    return RedirectResponse("/datasources", status_code=302)

