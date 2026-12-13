"""FastAPI app: the MCP endpoint at /mcp, the JSON API at /api, the web console, and (optionally) the Waker."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import FileResponse, JSONResponse

from .accounts import Accounts, AuthError
from .api import build_api
from .cache import Cache
from .config import Settings
from .db import Database
from .mailer import Mailer
from .mcp_server import build_mcp
from .service import Inbox, InboxError, NotFound, TooMany
from .waker import Waker

log = logging.getLogger("bot_inbox")

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")


class BearerGate:
    """Reject /mcp requests that don't carry a valid bot token, before the MCP layer sees them."""

    def __init__(self, app, get_inbox):
        self.app, self.get_inbox = app, get_inbox

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            auth = headers.get("authorization", "")
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            if not await self.get_inbox().auth_bot(token):
                resp = JSONResponse({"error": "missing or invalid bot token"}, status_code=401,
                                    headers={"WWW-Authenticate": "Bearer"})
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


class McpSlash:
    """Serve /mcp and /mcp/ the same, since some hosts don't follow redirects."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope, path="/mcp/", raw_path=b"/mcp/")
        await self.app(scope, receive, send)


class SecurityHeaders:
    def __init__(self, app, csp: str):
        self.app, self.csp = app, csp

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                extra = {b"x-content-type-options": b"nosniff", b"referrer-policy": b"no-referrer",
                         b"x-frame-options": b"DENY"}
                if not path.startswith("/mcp"):
                    extra[b"content-security-policy"] = self.csp.encode()
                if path.startswith("/api"):
                    extra[b"cache-control"] = b"no-store"
                present = {k.lower() for k, _ in headers}
                headers += [(k, v) for k, v in extra.items() if k not in present]
                message = dict(message, headers=headers)
            await send(message)

        await self.app(scope, receive, send_with_headers)


class JsonOnly:
    """Changes to /api must be JSON. Together with SameSite cookies this blocks cross-site form posts."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope.get("path", "").startswith("/api/")
                and scope.get("method") in ("POST", "PUT", "PATCH", "DELETE")):
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            ctype = headers.get("content-type", "")
            has_body = headers.get("content-length", "0") not in ("", "0") or "transfer-encoding" in headers
            if has_body and not ctype.startswith("application/json"):
                await JSONResponse({"detail": "send JSON (Content-Type: application/json)"}, status_code=415)(
                    scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None, *, run_waker: bool | None = None,
               http: httpx.AsyncClient | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.check()
    run_waker = settings.run_waker if run_waker is None else run_waker
    state: dict = {}

    def get_inbox() -> Inbox:
        return state["inbox"]

    def get_accounts() -> Accounts:
        return state["accounts"]

    def get_http() -> httpx.AsyncClient:
        return state["http"]

    mcp = build_mcp(get_inbox, get_http)
    public_host = urlsplit(settings.public_url).netloc
    allowed = settings.allowed_hosts + [public_host, "127.0.0.1:*", "localhost:*", "[::1]:*", "127.0.0.1", "localhost"]
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed,
                                                     allowed_origins=[]))

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        db = Database(settings.database_url)
        cache = Cache(settings.redis_url)
        client = http or httpx.AsyncClient(timeout=settings.wake_timeout_seconds, follow_redirects=False)
        mailer = Mailer(settings)
        inbox = Inbox(db, cache, settings)
        state.update(db=db, cache=cache, http=client, mailer=mailer, inbox=inbox,
                     accounts=Accounts(db, cache, settings, mailer))
        waker = Waker(inbox, settings, client)
        state["waker"] = waker
        stop = asyncio.Event()
        task = asyncio.create_task(waker.run_forever(stop)) if run_waker else None
        async with mcp.session_manager.run():
            yield
        stop.set()
        if task:
            await task
        if http is None:
            await client.aclose()
        await cache.close()
        await db.close()

    app = FastAPI(title="bot-inbox", version="1.0.0", lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    app.state.inbox_state = state

    @app.exception_handler(InboxError)
    async def inbox_error(request: Request, exc: InboxError):
        if isinstance(exc, TooMany):
            return JSONResponse({"detail": str(exc)}, status_code=429, headers={"Retry-After": str(exc.retry_after)})
        if isinstance(exc, AuthError):
            return JSONResponse({"detail": str(exc)}, status_code=401)
        if isinstance(exc, NotFound):
            return JSONResponse({"detail": str(exc)}, status_code=404)
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        msgs = []
        for e in exc.errors():
            loc = ".".join(str(x) for x in e.get("loc", []) if x != "body")
            msgs.append(f"{loc}: {e.get('msg')}" if loc else str(e.get("msg")))
        return JSONResponse({"detail": "; ".join(msgs) or "invalid request"}, status_code=422)

    @app.get("/health")
    async def health():
        out = {"ok": True}
        try:
            await state["db"].val("SELECT 1")
        except Exception:
            out.update(ok=False, db="down")
        try:
            await state["cache"].ping()
        except Exception:
            out.update(ok=False, redis="down")
        return JSONResponse(out, status_code=200 if out["ok"] else 503)

    app.include_router(build_api(get_inbox, get_accounts, settings))
    app.mount("/mcp", BearerGate(mcp_app, get_inbox))

    # --- the web console (a built Vue app). Unknown paths fall back to index.html for client-side routes.
    static_dir = os.path.abspath(settings.static_dir)

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "mcp")):
            return JSONResponse({"detail": "not found"}, status_code=404)
        index = os.path.join(static_dir, "index.html")
        if path:
            full = os.path.abspath(os.path.join(static_dir, path))
            if full.startswith(static_dir + os.sep) and os.path.isfile(full):
                cache = "public, max-age=31536000, immutable" if "/assets/" in full else "no-cache"
                return FileResponse(full, headers={"cache-control": cache})
        if os.path.isfile(index):
            return FileResponse(index, headers={"cache-control": "no-cache"})
        return JSONResponse({"detail": "web console not built; run `npm run build` in web/ (see README)"},
                            status_code=404)

    app.add_middleware(JsonOnly)
    app.add_middleware(SecurityHeaders, csp=CSP)
    app.add_middleware(McpSlash)
    return app


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = Settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port, proxy_headers=True,
                forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"))


if __name__ == "__main__":
    main()
