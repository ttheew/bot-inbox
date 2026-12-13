"""HTTP side of OAuth: discovery documents, client registration, the authorize redirect, token and revoke."""
from __future__ import annotations

import html
import json
from typing import Callable
from urllib.parse import parse_qsl

from fastapi import APIRouter, Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .accounts import client_ip
from .oauth import OAuth, OAuthError, PageError

NO_STORE = {"cache-control": "no-store", "pragma": "no-cache"}
CORS = {"access-control-allow-origin": "*", "access-control-allow-methods": "GET, POST, OPTIONS",
        "access-control-allow-headers": "authorization, content-type, mcp-protocol-version"}


def _ip(request: Request) -> str:
    return client_ip(dict(request.headers), request.client.host if request.client else None)


async def _form(request: Request) -> dict:
    """Token requests are application/x-www-form-urlencoded (RFC 6749); JSON is accepted too."""
    raw = await request.body()
    if len(raw) > 16_384:
        raise OAuthError("invalid_request", "request too large")
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise OAuthError("invalid_request", "body is not valid JSON") from None
        return {k: str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    return dict(parse_qsl(raw.decode("utf-8", "replace"), keep_blank_values=False))


def _error(e: OAuthError) -> JSONResponse:
    headers = dict(NO_STORE, **CORS)
    if e.status == 401:
        headers["www-authenticate"] = 'Basic realm="bot-inbox"'
    return JSONResponse(e.body(), status_code=e.status, headers=headers)


def _page(message: str, status: int = 400) -> HTMLResponse:
    body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            "<title>Bot Inbox sign-in</title><h1>Bot Inbox could not start the sign-in</h1>"
            f"<p>{html.escape(message)}</p>")
    return HTMLResponse(body, status_code=status, headers=NO_STORE)


def build_oauth_router(get_oauth: Callable[[], OAuth]) -> APIRouter:
    r = APIRouter()

    # ------------------------------------------------------------------ discovery
    @r.get("/.well-known/oauth-authorization-server", include_in_schema=False)
    async def as_metadata() -> JSONResponse:
        return JSONResponse(get_oauth().server_metadata(), headers=CORS)

    @r.get("/.well-known/oauth-protected-resource/mcp/owner", include_in_schema=False)
    @r.get("/.well-known/oauth-protected-resource/mcp/owner/", include_in_schema=False)
    @r.get("/.well-known/oauth-protected-resource", include_in_schema=False)
    async def owner_resource() -> JSONResponse:
        return JSONResponse(get_oauth().resource_metadata("owner"), headers=CORS)

    @r.get("/.well-known/oauth-protected-resource/mcp", include_in_schema=False)
    @r.get("/.well-known/oauth-protected-resource/mcp/", include_in_schema=False)
    async def bot_resource() -> JSONResponse:
        return JSONResponse(get_oauth().resource_metadata("bot"), headers=CORS)

    @r.options("/.well-known/{rest:path}", include_in_schema=False)
    @r.options("/oauth/{rest:path}", include_in_schema=False)
    async def preflight(rest: str) -> Response:
        return Response(status_code=204, headers=CORS)

    # ------------------------------------------------------------------ registration (RFC 7591)
    @r.post("/oauth/register", include_in_schema=False)
    async def register(request: Request) -> JSONResponse:
        try:
            try:
                body = json.loads(await request.body() or b"null")
            except ValueError:
                raise OAuthError("invalid_client_metadata", "send the client metadata as JSON") from None
            out = await get_oauth().register(body, ip=_ip(request))
        except OAuthError as e:
            return _error(e)
        return JSONResponse(out, status_code=201, headers=dict(NO_STORE, **CORS))

    # ------------------------------------------------------------------ authorization
    @r.get("/oauth/authorize", include_in_schema=False)
    async def authorize(request: Request) -> Response:
        try:
            url = await get_oauth().start(dict(request.query_params), ip=_ip(request))
        except PageError as e:
            return _page(str(e))
        return RedirectResponse(url, status_code=302, headers=NO_STORE)

    # ------------------------------------------------------------------ token and revoke
    @r.post("/oauth/token", include_in_schema=False)
    async def token(request: Request) -> JSONResponse:
        try:
            out = await get_oauth().token(await _form(request), request.headers.get("authorization", ""))
        except OAuthError as e:
            return _error(e)
        return JSONResponse(out, headers=dict(NO_STORE, **CORS))

    @r.post("/oauth/revoke", include_in_schema=False)
    async def revoke(request: Request) -> Response:
        try:
            await get_oauth().revoke(await _form(request), request.headers.get("authorization", ""))
        except OAuthError as e:
            return _error(e)
        return JSONResponse({}, headers=dict(NO_STORE, **CORS))

    return r
