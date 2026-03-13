"""
Auth router — login and logout.
"""
import bcrypt
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from db import get_pool
from session import create_session, destroy_session, get_session

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if get_session(request):
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@router.post("/login")
async def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    pool = get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id::text, username, display_name, password_hash, role
            FROM gaia.users
            WHERE username = $1 AND is_active = TRUE
            """,
            username,
        )

    error = None
    if not row:
        error = "Invalid username or password"
    else:
        valid = bcrypt.checkpw(
            password.encode(), row["password_hash"].encode()
        )
        if not valid:
            error = "Invalid username or password"

    if error:
        return templates.TemplateResponse(
            "login.html", {"request": request, "error": error}, status_code=401
        )

    response = RedirectResponse("/", status_code=302)
    create_session(response, {
        "user_id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "role": row["role"],
    })
    return response


@router.post("/logout")
async def logout(request: Request):
    response = RedirectResponse("/login", status_code=302)
    destroy_session(request, response)
    return response
