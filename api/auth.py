"""
FastAPI dependency functions for authentication and authorization.

Usage in routers:
    @router.get("/admin")
    async def admin_page(user=Depends(require_admin)):
        ...
"""
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from session import get_session


def get_current_user(request: Request) -> dict:
    """
    Dependency: returns session data if authenticated.
    Redirects to /login for browser requests, raises 401 for API requests.
    """
    session = get_session(request)
    if not session:
        # Check if this is an HTMX request
        if request.headers.get("HX-Request"):
            raise HTTPException(status_code=401, detail="Session expired")
        raise HTTPException(
            status_code=302,
            headers={"Location": "/login"},
            detail="Not authenticated",
        )
    return session


def require_role(*roles: str):
    """
    Dependency factory: requires one of the given roles.
    Usage: Depends(require_role("admin", "capo_missione"))
    """
    def _check(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return _check


# Convenience role dependencies
require_admin = require_role("admin")
require_capo_missione = require_role("admin", "capo_missione")
require_operatore = require_role("admin", "capo_missione", "operatore")


def optional_user(request: Request) -> dict | None:
    """
    Dependency: returns session data if authenticated, None otherwise.
    Used for public pages that show read-only content to anonymous users
    but adapt the UI when a logged-in user is present (e.g. show action buttons).
    """
    return get_session(request)
