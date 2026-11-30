"""Who is making the current request, for code that has no request object (the Claude calls).

A small ASGI middleware reads the user name from the Authorization header and keeps it in a context variable for the length of the request.
It is only used to choose WHICH Claude token a call uses (shared / the user's own / none); it is never trusted for access: every route still
checks the password itself, so a wrong claim fails with 401 before any Claude call.
"""
import base64
from contextvars import ContextVar
from typing import Optional

current_username: ContextVar[Optional[str]] = ContextVar("current_username", default=None)


def _name_from_headers(headers) -> Optional[str]:
    for key, value in headers:
        if key == b"authorization" and value[:6].lower() == b"basic ":
            try:
                return base64.b64decode(value[6:]).decode("utf-8").split(":", 1)[0] or None
            except Exception:  # noqa: BLE001 - a malformed header simply names nobody
                return None
    return None


class RequestUserMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        marker = current_username.set(_name_from_headers(scope.get("headers", [])))
        try:
            await self.app(scope, receive, send)
        finally:
            current_username.reset(marker)
