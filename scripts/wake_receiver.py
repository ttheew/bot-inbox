"""A tiny local webhook receiver for testing wake-ups. It checks the Standard Webhooks signature.

    WAKE_SECRET=whsec_... python scripts/wake_receiver.py 9000
"""
from __future__ import annotations

import json
import os
import sys
import time

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bot_inbox.security import verify_webhook  # noqa: E402

RECEIVED: list[dict] = []


def make_app(secrets: dict[str, str]) -> Starlette:
    """secrets maps a path (e.g. "/grok") to the signing secret of the bot it stands for."""

    async def hook(request: Request):
        body = await request.body()
        path = request.url.path
        secret = secrets.get(path)
        ok = verify_webhook(secret, dict(request.headers), body, now=time.time()) if secret else None
        RECEIVED.append({"path": path, "signature_ok": ok, "headers": dict(request.headers), "body": body})
        print(f"wake on {path}: signature_ok={ok} body={body.decode()[:200]}", flush=True)
        if ok is False:
            return JSONResponse({"error": "bad signature"}, status_code=401)
        try:
            data = json.loads(body)
        except ValueError:
            data = {}
        if isinstance(data, dict) and data.get("type") == "verification":  # MCP Events subscription check
            return JSONResponse({"challenge": data.get("challenge")})
        return JSONResponse({"ok": True})

    return Starlette(routes=[Route("/{name}", hook, methods=["POST"])])


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9000
    uvicorn.run(make_app({"/" + k.lower(): v for k, v in os.environ.items() if k.startswith("WAKE_SECRET")} or
                         {"/hook": os.environ.get("WAKE_SECRET", "")}), host="127.0.0.1", port=port)
