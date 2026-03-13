"""
Admin router — user management.
"""
import bcrypt
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin
from db import get_pool

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="templates")


@router.get("/users", response_class=HTMLResponse)
async def users_list(request: Request, user=Depends(require_admin)):
    pool = get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id::text, username, display_name, email, role,
                   is_active, created_at
            FROM gaia.users ORDER BY username
            """
        )
    _langlocal = get_lang(request)
    _tlocal    = make_t(_langlocal)
    return templates.TemplateResponse(
        "admin/users.html",
        {"request": request, "t": _tlocal, "lang": _langlocal, "user": user, "users": [dict(r) for r in rows]},
    )


@router.get("/users/new", response_class=HTMLResponse)
async def user_new(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/user_form.html",
        {"request": request, "t": _tlocal, "lang": _langlocal, "user": user, "target": None, "error": None},
    )


@router.post("/users/new")
async def user_create(
    request: Request,
    user=Depends(require_admin),
    username: str = Form(...),
    display_name: str = Form(...),
    email: str = Form(""),
    role: str = Form("operatore"),
    password: str = Form(...),
):
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    pool = get_pool()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO gaia.users
                    (username, display_name, email, role, password_hash)
                VALUES ($1, $2, NULLIF($3,''), $4::gaia.user_role, $5)
                """,
                username, display_name, email, role, pw_hash,
            )
    except Exception as exc:
        _langlocal = get_lang(request)
        _tlocal    = make_t(_langlocal)
        return templates.TemplateResponse(
            "admin/user_form.html",
            {"request": request, "t": _tlocal, "lang": _langlocal, "user": user,
             "target": None, "error": str(exc)},
            status_code=400,
        )
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/users/{target_id}/toggle")
async def user_toggle(
    request: Request, target_id: str, user=Depends(require_admin)
):
    """Toggle user is_active. Cannot deactivate yourself."""
    if target_id == user["user_id"]:
        return RedirectResponse("/admin/users", status_code=302)
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE gaia.users SET is_active = NOT is_active WHERE id=$1::uuid",
            target_id,
        )
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/users/{target_id}/reset-password")
async def user_reset_password(
    request: Request,
    target_id: str,
    user=Depends(require_admin),
    new_password: str = Form(...),
):
    pw_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    pool = get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE gaia.users SET password_hash=$1 WHERE id=$2::uuid",
            pw_hash, target_id,
        )
    return RedirectResponse("/admin/users", status_code=302)