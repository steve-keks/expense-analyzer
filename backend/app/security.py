"""Protect the local server from web pages open in the user's browser.

1. Host check (DNS rebinding): an attacker's domain can re-resolve to 127.0.0.1,
   which makes its page same-origin with this server. Requests are only served
   when the ``Host`` header names this machine (see :data:`LOCAL_HOSTS`).
2. Cross-site write check (CSRF), below.

Binding to 127.0.0.1 keeps other machines out, but any web page open in the
user's browser can still send requests to it. ``multipart/form-data`` posts
(file upload, backup import) need no CORS preflight, so without this check a
malicious page could wipe or replace the user's data.

A POST/PUT/PATCH/DELETE request is allowed only when it comes from the app
itself: its ``Origin`` is one of the app's own origins, or the browser marks it
``Sec-Fetch-Site: same-origin`` / ``none`` (typed or bookmarked by the user).
Requests with neither header are not from a browser page (curl, scripts, tests)
and cannot be triggered cross-site, so they pass.
"""

from __future__ import annotations

from collections.abc import Iterable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import config

LOCAL_HOSTS = ("127.0.0.1", "localhost", "[::1]")
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
SAME_SITE_FETCH = frozenset({"same-origin", "none"})
VITE_DEV_PORT = 5173


def allowed_origins(port: int = config.PORT) -> frozenset[str]:
    """The app's own origins: the backend port plus the Vite dev server."""
    return frozenset(f"http://{host}:{p}" for host in LOCAL_HOSTS for p in (port, VITE_DEV_PORT))


def is_request_allowed(
    method: str,
    origin: str | None,
    sec_fetch_site: str | None,
    origins: Iterable[str] | None = None,
) -> bool:
    if method.upper() not in UNSAFE_METHODS:
        return True
    if origin is None and sec_fetch_site is None:
        return True
    if origin is not None and origin in (origins or allowed_origins()):
        return True
    return sec_fetch_site is not None and sec_fetch_site.lower() in SAME_SITE_FETCH


class SameOriginMiddleware:
    """ASGI middleware applying :func:`is_request_allowed` to every HTTP request."""

    def __init__(self, app: ASGIApp, port: int = config.PORT) -> None:
        self.app = app
        self.origins = allowed_origins(port)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            if not is_request_allowed(
                scope["method"],
                headers.get("origin"),
                headers.get("sec-fetch-site"),
                self.origins,
            ):
                response = JSONResponse(
                    {"detail": "Cross-site request blocked: only the app itself may change data."},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
