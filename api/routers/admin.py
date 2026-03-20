"""
Admin router — user management.
"""
import uuid

import bcrypt
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from i18n import get_lang, make_t
from auth import require_admin
from db import get_conn

router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="templates")

VALID_ROLES = ("admin", "chief_scientist", "operator")


def _ctx(request: Request, **kw) -> dict:
    lang = get_lang(request)
    return {"request": request, "t": make_t(lang), "lang": lang, **kw}


@router.get("/users", response_class=HTMLResponse)
async def users_list(request: Request, user=Depends(require_admin)):
    async with get_conn() as conn:
        async with conn.execute(
            "SELECT id, username, display_name, email, role, is_active, created_at "
            "FROM users ORDER BY username"
        ) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
    return templates.TemplateResponse(
        "admin/users.html",
        _ctx(request, user=user, users=rows, valid_roles=VALID_ROLES),
    )


@router.get("/users/new", response_class=HTMLResponse)
async def user_new(request: Request, user=Depends(require_admin)):
    return templates.TemplateResponse(
        "admin/user_form.html",
        _ctx(request, user=user, target=None, error=None, valid_roles=VALID_ROLES),
    )


@router.post("/users/new")
async def user_create(
    request: Request,
    user=Depends(require_admin),
    username:     str = Form(...),
    display_name: str = Form(...),
    email:        str = Form(""),
    role:         str = Form("operator"),
    password:     str = Form(...),
):
    if role not in VALID_ROLES:
        role = "operator"
    pw_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    new_id  = str(uuid.uuid4())
    try:
        async with get_conn() as conn:
            await conn.execute(
                "INSERT INTO users (id, username, display_name, email, role, password_hash) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (new_id, username, display_name, email or None, role, pw_hash),
            )
            await conn.commit()
    except Exception as exc:
        return templates.TemplateResponse(
            "admin/user_form.html",
            _ctx(request, user=user, target=None, error=str(exc), valid_roles=VALID_ROLES),
            status_code=400,
        )
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/users/{target_id}/toggle")
async def user_toggle(request: Request, target_id: str, user=Depends(require_admin)):
    """Toggle is_active. Admin cannot deactivate themselves."""
    if target_id == user["user_id"]:
        return RedirectResponse("/admin/users", status_code=302)
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE users SET is_active = 1 - is_active WHERE id = ?",
            (target_id,),
        )
        await conn.commit()
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/users/{target_id}/reset-password")
async def user_reset_password(
    request: Request,
    target_id:    str,
    user=Depends(require_admin),
    new_password: str = Form(...),
):
    pw_hash = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (pw_hash, target_id),
        )
        await conn.commit()
    return RedirectResponse("/admin/users", status_code=302)
