"""
Server-side session management using signed cookies (itsdangerous).

The cookie contains only the session ID (UUID). Session data is stored
in memory (dict) on the server. For a shipboard single-instance deployment
this is perfectly adequate — no Redis required.

Session data structure:
    {
        "user_id":   str (UUID),
        "username":  str,
        "role":      str,
    }
"""
import uuid
from typing import Any

from fastapi import Cookie, Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from config import settings

_COOKIE_NAME = "gaia_session"

# In-memory session store: session_id -> data dict
_sessions: dict[str, dict[str, Any]] = {}

_signer = URLSafeTimedSerializer(settings.secret_key, salt="gaia-session")


def _sign(session_id: str) -> str:
    return _signer.dumps(session_id)


def _unsign(token: str) -> str | None:
    try:
        return _signer.loads(token, max_age=settings.session_max_age)
    except (BadSignature, SignatureExpired):
        return None


def create_session(response: Response, data: dict[str, Any]) -> str:
    """Create a new session, set the cookie, return session_id."""
    session_id = str(uuid.uuid4())
    _sessions[session_id] = data
    token = _sign(session_id)
    response.set_cookie(
        key=_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=settings.session_max_age,
    )
    return session_id


def get_session(request: Request) -> dict[str, Any] | None:
    """Return session data for the current request, or None if not authenticated."""
    token = request.cookies.get(_COOKIE_NAME)
    if not token:
        return None
    session_id = _unsign(token)
    if not session_id:
        return None
    return _sessions.get(session_id)


def destroy_session(request: Request, response: Response):
    """Invalidate the session and clear the cookie."""
    token = request.cookies.get(_COOKIE_NAME)
    if token:
        session_id = _unsign(token)
        if session_id:
            _sessions.pop(session_id, None)
    response.delete_cookie(_COOKIE_NAME)
