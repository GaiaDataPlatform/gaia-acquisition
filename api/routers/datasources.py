"""
Datasources router — list, create, edit, toggle active/inactive.

Changes to datasource configuration are picked up by the ingestor
on its next poll cycle (~30s). The ingestor writes back runtime_status,
last_seen_at and last_error so the UI always shows live state.
"""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin, require_operatore
from db import get_pool

router = APIRouter(prefix="/datasources")
templates = Jinja2Templates(directory="templates")

# Full column set returned for the list view (includes runtime fields)
_LIST_QUERY = """
    SELECT id::text, name, description, protocol,
           host::text, port, parser_hint, is_active, notes,
           runtime_status, last_seen_at, last_error, msg_count_total,
           created_at
    FROM gaia.datasources
    ORDER BY name
"""

# Single-row query used after toggle and for the edit form
_ROW_QUERY = """
    SELECT id::text, name, description, protocol,
           host::text, port, parser_hint, is_active, notes,
           runtime_status, last_seen_at, last_error, msg_count_total
    FROM gaia.datasources WHERE id=$1::uuid
"""


def _ctx(request: Request, **kw) -> dict:
    """Build the common template context, injecting i18n helpers."""
    lang = get_lang(request)
    return {"request": request, "t": make_t(lang), "lang": lang, **kw}


# ── List ──────────────────────────────────────────────────────────────────

@router.get("", response_class=HTMLResponse)
async def datasources_list(request: Request, user=Depends(require_operatore)):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(_LIST_QUERY)
    return templates.TemplateResponse(
        "datasources/list.html",
        _ctx(request, user=user, datasources=[dict(r) for r in rows]),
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
    name: str = Form(...),
    description: str = Form(""),
    protocol: str = Form("udp_broadcast"),
    host: str = Form(...),
    port: int = Form(...),
    parser_hint: str = Form(""),
    notes: str = Form(""),
):
    pool = get_pool()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO gaia.datasources
                    (name, description, protocol, host, port, parser_hint, notes)
                VALUES ($1, NULLIF($2,''), $3::gaia.source_protocol,
                        $4::inet, $5, NULLIF($6,''), NULLIF($7,''))
                """,
                name, description, protocol, host, port, parser_hint, notes,
            )
    except Exception as exc:
        return templates.TemplateResponse(
            "datasources/form.html",
            _ctx(request, user=user, ds=None, error=str(exc)),
            status_code=400,
        )
    return RedirectResponse("/datasources", status_code=302)


# ── Edit ──────────────────────────────────────────────────────────────────

@router.get("/{ds_id}/edit", response_class=HTMLResponse)
async def datasource_edit(
    request: Request, ds_id: str, user=Depends(require_admin)
):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(_ROW_QUERY, ds_id)
    if not row:
        return RedirectResponse("/datasources", status_code=302)
    return templates.TemplateResponse(
        "datasources/form.html",
        _ctx(request, user=user, ds=dict(row), error=None),
    )


@router.post("/{ds_id}/edit")
async def datasource_update(
    request: Request,
    ds_id: str,
    user=Depends(require_admin),
    name: str = Form(...),
    description: str = Form(""),
    protocol: str = Form("udp_broadcast"),
    host: str = Form(...),
    port: int = Form(...),
    parser_hint: str = Form(""),
    notes: str = Form(""),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE gaia.datasources SET
                name=$1, description=NULLIF($2,''),
                protocol=$3::gaia.source_protocol,
                host=$4::inet, port=$5,
                parser_hint=NULLIF($6,''), notes=NULLIF($7,''),
                runtime_status='unknown', last_error=NULL
            WHERE id=$8::uuid
            """,
            name, description, protocol, host, port,
            parser_hint, notes, ds_id,
        )
    return RedirectResponse("/datasources", status_code=302)


# ── Toggle active/inactive ────────────────────────────────────────────────

@router.post("/{ds_id}/toggle")
async def datasource_toggle(
    request: Request, ds_id: str, user=Depends(require_admin)
):
    """
    Toggle is_active for a datasource.
    Resets runtime_status to 'unknown' so the ingestor re-evaluates.
    Returns an updated HTML row fragment when called via htmx.
    """
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE gaia.datasources
            SET is_active = NOT is_active,
                runtime_status = 'unknown',
                last_error = NULL
            WHERE id=$1::uuid
            """,
            ds_id,
        )
        row = await conn.fetchrow(_ROW_QUERY, ds_id)

    if request.headers.get("HX-Request"):
        # htmx partial — return only the updated <tr> fragment
        return templates.TemplateResponse(
            "datasources/row.html",
            _ctx(request, user=user, ds=dict(row)),
        )
    return RedirectResponse("/datasources", status_code=302)
