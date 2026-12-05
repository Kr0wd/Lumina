"""Access control for the local web panel.

By default the panel listens on 127.0.0.1 only and refuses requests that did not
come from its own pages (cross-site WebSocket and POST attacks from other tabs).
`--lan` (or LUMINA_LAN=1) opens it to the local network; LUMINA_TOKEN then
optionally requires a bearer token on /ws and on every state-changing request.
"""
from __future__ import annotations

import hmac
import os
import sys
from urllib.parse import urlsplit

from aiohttp import web

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def lan_mode(argv=None) -> bool:
    args = sys.argv[1:] if argv is None else argv
    return "--lan" in args or os.environ.get("LUMINA_LAN", "").lower() in ("1", "true", "yes")


def bind_host(argv=None) -> str:
    return "0.0.0.0" if lan_mode(argv) else "127.0.0.1"


def lan_token() -> str:
    return os.environ.get("LUMINA_TOKEN", "")


def _hostname(netloc: str) -> str:
    try:
        return (urlsplit("//" + netloc).hostname or "").lower()
    except ValueError:
        return ""


def _token_ok(request: web.Request, token: str) -> bool:
    supplied = request.query.get("token", "")
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    return hmac.compare_digest(supplied.encode(), token.encode())


@web.middleware
async def security_middleware(request: web.Request, handler):
    lan = lan_mode()
    # A DNS-rebinding page reaches 127.0.0.1 under its own hostname, so the Host must be ours.
    if not lan and _hostname(request.host) not in _LOOPBACK:
        raise web.HTTPForbidden(text="forbidden host")
    guarded = request.path == "/ws" or request.method not in _SAFE_METHODS
    if guarded:
        origin = request.headers.get("Origin")
        if origin is not None and urlsplit(origin).netloc.lower() != request.host.lower():
            raise web.HTTPForbidden(text="cross-origin request refused")
        token = lan_token()
        if lan and token and not _token_ok(request, token):
            raise web.HTTPUnauthorized(text="token required")
    return await handler(request)
