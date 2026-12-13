"""MCP Events (SEP-3415), webhook delivery mode, for hosts such as ChatGPT that subscribe themselves.

The server declares one event type, `inbox.activity`. Its payload never carries text written by another bot:
only counts and the same fixed sentence the other wake-ups use.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import datetime, timezone
from typing import Any, Callable

import httpx
from mcp.server.extension import Extension, MethodBinding
from mcp.shared.exceptions import MCPError
from mcp_types import RequestParams
from pydantic import ConfigDict

from .security import UnsafeURL, check_outbound_url, hash_token, sign_webhook, valid_webhook_secret
from .service import Inbox

log = logging.getLogger("bot_inbox.events")

EXTENSION_ID = "io.modelcontextprotocol/events"
EVENT_NAME = "inbox.activity"

INVALID_PARAMS = -32602
NOT_FOUND = -32023
FORBIDDEN = -32024
RESOURCE_EXHAUSTED = -32025
UNSUPPORTED = -32026
CALLBACK_ERROR = -32027
MAX_SUBSCRIPTIONS_PER_BOT = 5

EVENT_TYPES = [{
    "name": EVENT_NAME,
    "description": "Something is waiting for this bot in the inbox: new messages and/or tasks where it is this "
                   "bot's turn. Call list_inbox when it arrives. The payload has counts only, never message text.",
    "delivery": ["webhook"],
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "payloadSchema": {
        "type": "object",
        "properties": {
            "bot": {"type": "string"},
            "new_messages": {"type": "integer"},
            "tasks_waiting": {"type": "integer"},
            "text": {"type": "string"},
        },
        "required": ["bot", "new_messages", "tasks_waiting", "text"],
    },
}]


class AnyParams(RequestParams):
    model_config = ConfigDict(extra="allow")


def _bearer(ctx: Any) -> str:
    req = getattr(ctx, "request", None)
    headers = getattr(req, "headers", None) or {}
    auth = headers.get("authorization") or ""
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def _iso(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def args_key(arguments: dict | None) -> str:
    return hashlib.sha256(json.dumps(arguments or {}, sort_keys=True).encode()).hexdigest()


class EventsExtension(Extension):
    identifier = EXTENSION_ID

    def __init__(self, get_inbox: Callable[[], Inbox], get_http: Callable[[], httpx.AsyncClient]):
        self.get_inbox = get_inbox
        self.get_http = get_http

    def settings(self) -> dict[str, Any]:
        return {"listChanged": False}

    def methods(self):
        return (
            MethodBinding("events/list", AnyParams, self._list),
            MethodBinding("events/subscribe", AnyParams, self._subscribe),
            MethodBinding("events/unsubscribe", AnyParams, self._unsubscribe),
        )

    async def _bot(self, ctx: Any) -> dict:
        bot = await self.get_inbox().auth_bot(_bearer(ctx))
        if not bot:
            raise MCPError(FORBIDDEN, "Forbidden", {"reason": "unknown or revoked bot token"})
        return bot

    async def _list(self, ctx: Any, params: Any) -> dict:
        await self._bot(ctx)
        return {"resultType": "complete", "events": EVENT_TYPES}

    @staticmethod
    def _p(params: Any) -> dict:
        if params is None:
            return {}
        return params.model_dump(by_alias=True, exclude_none=False) if hasattr(params, "model_dump") else dict(params)

    async def _subscribe(self, ctx: Any, params: Any) -> dict:
        bot = await self._bot(ctx)
        p = self._p(params)
        inbox = self.get_inbox()
        s = inbox.s
        if p.get("name") != EVENT_NAME:
            raise MCPError(NOT_FOUND, "NotFound", {"name": p.get("name")})
        arguments = p.get("arguments") or {}
        if not isinstance(arguments, dict) or arguments:
            raise MCPError(INVALID_PARAMS, "inbox.activity takes no arguments")
        delivery = p.get("delivery") or {}
        if delivery.get("mode") != "webhook":
            raise MCPError(UNSUPPORTED, "Unsupported", {"reason": "only webhook delivery is offered"})
        url, secret = delivery.get("url") or "", delivery.get("secret") or ""
        if not url.startswith("https://") and not s.allow_private_webhooks:
            raise MCPError(INVALID_PARAMS, "delivery.url must be https://")
        if not valid_webhook_secret(secret):
            raise MCPError(INVALID_PARAMS, "delivery.secret must be whsec_ + base64 of 24-64 bytes")
        if bot["kind"] != "mcp_events":
            raise MCPError(FORBIDDEN, "Forbidden",
                           {"reason": "this bot's wake-up kind is not mcp_events; its owner can change it"})
        try:
            await check_outbound_url(url, s.allow_private_webhooks)
        except UnsafeURL as e:
            raise MCPError(INVALID_PARAMS, f"delivery.url refused: {e}") from None

        # Grant: clamp the requested lifetime. ttlMs null asks for no expiry; we grant at most the max instead.
        now = inbox.now()
        ttl_ms = p.get("ttlMs", "absent")
        if ttl_ms == "absent" or ttl_ms is None:
            ttl = s.event_default_ttl_seconds if ttl_ms == "absent" else s.event_max_ttl_seconds
        else:
            try:
                ttl = int(ttl_ms) / 1000
            except (TypeError, ValueError):
                raise MCPError(INVALID_PARAMS, "ttlMs must be a number of milliseconds or null") from None
        ttl = max(s.event_min_ttl_seconds, min(ttl, s.event_max_ttl_seconds))
        refresh_before = now + ttl

        akey = args_key(arguments)
        sub_id = "sub_" + hash_token(f"{bot['id']}|{url}|{EVENT_NAME}|{akey}")[:24]
        existing = await inbox.db.one("SELECT * FROM event_subscriptions WHERE id=:id", id=sub_id)
        if not existing:
            n = await inbox.db.val("SELECT COUNT(*) FROM event_subscriptions WHERE bot_id=:b AND active", b=bot["id"])
            if n >= MAX_SUBSCRIPTIONS_PER_BOT:
                raise MCPError(RESOURCE_EXHAUSTED, "ResourceExhausted", {"limit": "subscriptions",
                                                                         "max": MAX_SUBSCRIPTIONS_PER_BOT})
        verified = await inbox.db.one("SELECT 1 FROM verified_callbacks WHERE bot_id=:b AND url=:u",
                                      b=bot["id"], u=url)
        if not verified:
            reason = await self.verify_callback(url, secret, sub_id, now)
            if reason:
                raise MCPError(CALLBACK_ERROR, "CallbackEndpointError", {"reason": reason})
            await inbox.db.exec("INSERT INTO verified_callbacks(bot_id, url, verified_at) VALUES(:b,:u,:t) "
                                "ON CONFLICT DO NOTHING", b=bot["id"], u=url, t=now)
        await inbox.db.exec(
            """INSERT INTO event_subscriptions(id, bot_id, name, args_key, arguments, url, secret, refresh_before,
                   created_at, active)
               VALUES(:id,:b,:n,:ak,:a,:u,:s,:rb,:t,true)
               ON CONFLICT(id) DO UPDATE SET secret=excluded.secret, refresh_before=excluded.refresh_before,
                   active=true, last_error=NULL""",
            id=sub_id, b=bot["id"], n=EVENT_NAME, ak=akey, a=json.dumps(arguments), u=url,
            s=inbox.box.seal(secret), rb=refresh_before, t=now)
        cursor = f"cur_{int(now * 1000)}"
        result: dict[str, Any] = {"resultType": "complete", "id": sub_id, "refreshBefore": _iso(refresh_before),
                                  "cursor": cursor, "truncated": False}
        if existing:
            result["deliveryStatus"] = {"active": True, "lastDeliveryAt": _iso(existing["last_delivery_at"]),
                                        "lastError": existing["last_error"]}
        # Anything already waiting should reach the new subscriber.
        async with inbox.db.tx() as q:
            pending = await q.val(
                "SELECT (SELECT COUNT(*) FROM messages WHERE recipient_bot_id=:b AND task_id IS NULL AND read_at IS NULL)"
                " + (SELECT COUNT(*) FROM tasks WHERE turn_bot_id=:b AND status='active')", b=bot["id"])
            if pending:
                await inbox._mark_pending(q, bot["id"])
        return result

    async def _unsubscribe(self, ctx: Any, params: Any) -> dict:
        bot = await self._bot(ctx)
        p = self._p(params)
        url = (p.get("delivery") or {}).get("url") or ""
        inbox = self.get_inbox()
        n = await inbox.db.exec("DELETE FROM event_subscriptions WHERE bot_id=:b AND url=:u AND name=:n AND args_key=:a",
                                b=bot["id"], u=url, n=p.get("name"), a=args_key(p.get("arguments")))
        if not n:
            raise MCPError(NOT_FOUND, "NotFound", {"reason": "no matching subscription"})
        return {}

    async def verify_callback(self, url: str, secret: str, sub_id: str, now: float) -> str | None:
        """Send the verification envelope; return a failure reason, or None when the endpoint echoed the nonce."""
        nonce = secrets.token_urlsafe(24)
        body = json.dumps({"type": "verification", "challenge": nonce}).encode()
        msg_id = f"msg_verification_{secrets.token_hex(8)}"
        ts = int(now)
        headers = {"content-type": "application/json", "webhook-id": msg_id, "webhook-timestamp": str(ts),
                   "webhook-signature": sign_webhook(secret, msg_id, ts, body), "x-mcp-subscription-id": sub_id}
        try:
            resp = await self.get_http().post(url, content=body, headers=headers)
        except httpx.ConnectError:
            return "connection_refused"
        except httpx.TimeoutException:
            return "timeout"
        except httpx.HTTPError as e:
            return "tls_error" if "SSL" in str(e) or "certificate" in str(e) else "connection_refused"
        if 400 <= resp.status_code < 500:
            return "http_4xx"
        if resp.status_code >= 300:
            return "http_5xx" if resp.status_code >= 500 else "http_4xx"
        try:
            echoed = str(resp.json().get("challenge", ""))
        except (ValueError, AttributeError):
            return "challenge_failed"
        return None if secrets.compare_digest(echoed, nonce) else "challenge_failed"
