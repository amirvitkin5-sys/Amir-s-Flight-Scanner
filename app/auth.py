"""הגנת סיסמה פשוטה (HTTP Basic) לכל האתר וה-API — לשימוש כשהאתר רץ בענן."""
from __future__ import annotations

import base64
import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from .config import get_settings

OPEN_PATHS = {"/healthz"}


def _check(header: str, user: str, password: str) -> bool:
    if not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:]).decode("utf-8")
    except Exception:
        return False
    u, _, p = decoded.partition(":")
    # השוואה בזמן קבוע (מונע ניחוש לפי זמני תגובה)
    return secrets.compare_digest(u.encode(), user.encode()) & secrets.compare_digest(p.encode(), password.encode())


class PasswordMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in OPEN_PATHS:
            return await call_next(request)
        s = get_settings()
        if not s.app_password:
            if s.require_password:
                return PlainTextResponse(
                    "האתר נעול: הגדירו את המשתנה APP_PASSWORD בהגדרות השירות בענן והפעילו מחדש.\n"
                    "Site locked: set APP_PASSWORD in the hosting service's environment variables.",
                    status_code=503)
            return await call_next(request)
        if _check(request.headers.get("authorization", ""), s.app_username, s.app_password):
            return await call_next(request)
        return PlainTextResponse("נדרשת סיסמה", status_code=401,
                                 headers={"WWW-Authenticate": 'Basic realm="Flight Scanner", charset="UTF-8"'})
