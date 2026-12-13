"""The Waker: tells a bot's host that there is new activity, in the form that host accepts.

A wake-up never carries text written by another bot. It is always the same fixed sentence built here, so a
hostile message can't end up in a routine's or automation's starting prompt.

It can run inside the web process (RUN_WAKER=true) or as its own worker (`bot-inbox worker`). A Redis lock makes
sure only one waker ticks at a time, even with several processes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
from datetime import datetime, timezone

import httpx

from .config import Settings
from .events import EVENT_NAME
from .security import UnsafeURL, check_outbound_url, sign_webhook
from .service import Inbox

log = logging.getLogger("bot_inbox.waker")
TICK_LOCK = "waker:tick"
# The routine fire endpoint rejects requests without anthropic-version (HTTP 400). It accepts every version from
# 2023-06-01 on and behaves the same in each. A bot's extra wake headers can still override it.
ROUTINE_API_VERSION = "2023-06-01"


def wake_text(new_messages: int, task_turns: int) -> str:
    return (f"You have {new_messages} new message(s) and {task_turns} task turn(s) waiting in your bot inbox. "
            "Call list_inbox, then get_task for each task in tasks_waiting_on_your_turn.")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Waker:
    def __init__(self, inbox: Inbox, settings: Settings, http: httpx.AsyncClient | None = None):
        self.inbox = inbox
        self.s = settings
        self.http = http or httpx.AsyncClient(timeout=settings.wake_timeout_seconds, follow_redirects=False)

    async def run_forever(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:  # keep the loop alive; the next tick retries
                log.exception("waker tick failed")
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.s.waker_tick_seconds)
            except asyncio.TimeoutError:
                pass

    async def tick(self) -> None:
        cache = self.inbox.cache
        if not await cache.acquire(TICK_LOCK, ttl=max(30, int(self.s.wake_timeout_seconds * 3))):
            return
        try:
            await self.inbox.sweep()
            await self.send_due_wakes()
            await self.send_owner_alerts()
        finally:
            await cache.release(TICK_LOCK)

    # ------------------------------------------------------------------ bots
    async def send_due_wakes(self) -> None:
        ib, now = self.inbox, self.inbox.now()
        rows = await ib.db.all(
            """SELECT w.bot_id, w.pending_since, w.event_id, w.attempts, w.last_wake_at, w.last_read_at,
                      b.handle, b.kind, b.wake_url, b.wake_secret, b.wake_headers, b.wakes_per_day
               FROM wake_state w JOIN bots b ON b.id=w.bot_id
               WHERE w.pending AND w.pending_since<=:due AND w.next_attempt_at<=:now AND b.status='active'
               LIMIT 200""", due=now - self.s.wake_batch_seconds, now=now)
        for r in rows:
            try:
                await self._wake_one(r)
            except Exception:
                log.exception("wake of %s failed", r["handle"])

    async def _wake_one(self, r: dict) -> None:
        ib, now, bot_id = self.inbox, self.inbox.now(), r["bot_id"]
        # Hold back a repeat wake-up while the last one hasn't been acted on yet.
        if r["last_wake_at"] and now - r["last_wake_at"] < self.s.wake_suppress_seconds and (
                r["last_read_at"] is None or r["last_read_at"] < r["last_wake_at"]):
            return
        used = await ib.db.val("SELECT COUNT(*) FROM wake_log WHERE bot_id=:b AND ok AND at>:t", b=bot_id, t=now - 86400)
        if used >= r["wakes_per_day"]:
            await ib.db.exec("UPDATE wake_state SET pending=false, pending_since=NULL, last_error=:e WHERE bot_id=:b",
                             e="daily wake budget used up", b=bot_id)
            return
        unread = await ib.db.val("SELECT COUNT(*) FROM messages WHERE recipient_bot_id=:b AND task_id IS NULL "
                                 "AND read_at IS NULL AND acked_at IS NULL", b=bot_id)
        turns = await ib.db.val("SELECT COUNT(*) FROM tasks WHERE turn_bot_id=:b AND status='active'", b=bot_id)
        if unread == 0 and turns == 0:
            await ib.db.exec("UPDATE wake_state SET pending=false, pending_since=NULL WHERE bot_id=:b", b=bot_id)
            return
        event_id = r["event_id"] or f"evt_{secrets.token_hex(12)}"  # reused across retries
        await ib.db.exec("UPDATE wake_state SET event_id=:e WHERE bot_id=:b", e=event_id, b=bot_id)

        if r["kind"] == "mcp_events":
            status, detail = await self._deliver_events(r, event_id, unread, turns)
        else:
            status, detail = await self._deliver(r, event_id, unread, turns)
        ok = status is not None and 200 <= status < 300
        async with ib.db.tx() as q:
            await q.exec("INSERT INTO wake_log(bot_id, at, event_id, ok, detail) VALUES(:b,:t,:e,:ok,:d)",
                         b=bot_id, t=now, e=event_id, ok=ok, d=detail)
            if ok:
                await q.exec("UPDATE wake_state SET pending=false, pending_since=NULL, event_id=NULL, attempts=0, "
                             "last_wake_at=:t, last_error=NULL WHERE bot_id=:b", t=now, b=bot_id)
            elif status in (410, 413) or status == -1:
                await q.exec("UPDATE wake_state SET pending=false, pending_since=NULL, event_id=NULL, last_error=:e "
                             "WHERE bot_id=:b", e=detail, b=bot_id)
                if status == 410:
                    await q.exec("UPDATE bots SET status='wake_gone' WHERE id=:b", b=bot_id)
            else:
                attempts = r["attempts"] + 1
                if attempts >= self.s.wake_max_attempts:
                    await q.exec("UPDATE wake_state SET pending=false, pending_since=NULL, event_id=NULL, attempts=:a, "
                                 "last_error=:e WHERE bot_id=:b", a=attempts, e=detail, b=bot_id)
                    await q.exec("UPDATE bots SET status='wake_failing' WHERE id=:b", b=bot_id)
                else:
                    await q.exec("UPDATE wake_state SET attempts=:a, next_attempt_at=:n, last_error=:e WHERE bot_id=:b",
                                 a=attempts, n=now + min(5 * 2 ** attempts, 900), e=detail, b=bot_id)
        await ib.cache.delete(f"auth:bot:{await ib.db.val('SELECT token_hash FROM bots WHERE id=:b', b=bot_id)}")
        log.info("wake %s -> %s (%s)", r["handle"], status, detail)

    async def _post(self, url: str, body: bytes, headers: dict) -> tuple[int | None, str]:
        try:
            await check_outbound_url(url, self.s.allow_private_webhooks)
        except UnsafeURL as e:
            return -1, f"refused: {e}"
        try:
            resp = await self.http.post(url, content=body, headers=headers)
            return resp.status_code, f"HTTP {resp.status_code}"
        except httpx.HTTPError as e:
            return None, f"{type(e).__name__}: {e}"[:300]

    async def _deliver(self, r: dict, event_id: str, unread: int, turns: int) -> tuple[int | None, str]:
        box = self.inbox.box
        text = wake_text(unread, turns)
        extra = json.loads(box.open(r["wake_headers"])) if r["wake_headers"] else {}
        secret = box.open(r["wake_secret"])
        ts = int(self.inbox.now())
        if r["kind"] == "claude_routine":
            body = json.dumps({"text": text}).encode()
            headers = {"content-type": "application/json", "anthropic-version": ROUTINE_API_VERSION}
            if secret:
                headers["authorization"] = f"Bearer {secret}"
        else:  # webhook, grok_automation: Standard Webhooks
            payload = {"type": "inbox.activity", "timestamp": _iso(ts),
                       "data": {"bot": r["handle"], "new_messages": unread, "tasks_waiting": turns, "text": text}}
            body = json.dumps(payload).encode()
            headers = {"content-type": "application/json", "webhook-id": event_id, "webhook-timestamp": str(ts),
                       "webhook-signature": sign_webhook(secret or "", event_id, ts, body)}
        headers.update({str(k): str(v) for k, v in extra.items()})
        if not r["wake_url"]:
            return -1, "no wake URL set"
        return await self._post(r["wake_url"], body, headers)

    async def _deliver_events(self, r: dict, event_id: str, unread: int, turns: int) -> tuple[int | None, str]:
        ib, now = self.inbox, self.inbox.now()
        subs = await ib.db.all("SELECT * FROM event_subscriptions WHERE bot_id=:b AND active AND name=:n "
                               "AND (refresh_before IS NULL OR refresh_before > :t)", b=r["bot_id"], n=EVENT_NAME, t=now)
        if not subs:
            return -1, "no active MCP Events subscription (the host has to subscribe or renew)"
        results: list[tuple[int | None, str]] = []
        for sub in subs:
            occ_id = f"{event_id}_{sub['id'][-8:]}"  # scoped to the subscription; same across retries
            ts = int(now)
            body = json.dumps({"eventId": occ_id, "name": EVENT_NAME, "timestamp": _iso(ts),
                               "data": {"bot": r["handle"], "new_messages": unread, "tasks_waiting": turns,
                                        "text": wake_text(unread, turns)},
                               "cursor": f"cur_{int(now * 1000)}"}).encode()
            secret = ib.box.open(sub["secret"])
            headers = {"content-type": "application/json", "webhook-id": occ_id, "webhook-timestamp": str(ts),
                       "webhook-signature": sign_webhook(secret, occ_id, ts, body), "x-mcp-subscription-id": sub["id"]}
            status, detail = await self._post(sub["url"], body, headers)
            ok = status is not None and 200 <= status < 300
            if ok:
                await ib.db.exec("UPDATE event_subscriptions SET last_delivery_at=:t, last_error=NULL WHERE id=:id",
                                 t=now, id=sub["id"])
            elif status in (410, 413, -1):
                await ib.db.exec("UPDATE event_subscriptions SET active=false, last_error=:e WHERE id=:id",
                                 e=detail, id=sub["id"])
            else:
                await ib.db.exec("UPDATE event_subscriptions SET last_error=:e WHERE id=:id", e=detail, id=sub["id"])
            results.append((status, detail))
        for st, d in results:
            if st is not None and 200 <= st < 300:
                return st, d
        for st, d in results:
            if st not in (410, 413, -1):
                return st, d  # retry later
        return -1, results[0][1]  # every subscription is gone; one gone subscription doesn't make the bot gone

    # ------------------------------------------------------------------ owners
    async def send_owner_alerts(self) -> None:
        ib = self.inbox
        rows = await ib.db.all(
            "SELECT a.id, a.task_id, a.kind, a.attempts, u.handle, u.notify_url, u.notify_secret "
            "FROM owner_alerts a JOIN users u ON u.id=a.owner_id WHERE a.sent_at IS NULL AND a.attempts<5 "
            "ORDER BY a.id LIMIT 20")
        for r in rows:
            ok = True
            if r["notify_url"]:
                msg_id = f"alert_{r['id']}"
                ts = int(ib.now())
                title = await ib.db.val("SELECT title FROM tasks WHERE id=:id", id=r["task_id"]) if r["task_id"] else None
                payload = {"type": "owner.attention", "timestamp": _iso(ts), "data": {
                    "owner": "@" + r["handle"], "task_id": r["task_id"], "status": r["kind"],
                    "url": f"{self.s.public_url}/tasks/{r['task_id']}" if r["task_id"] else self.s.public_url,
                    "text": f"Your bots' task {r['task_id']} is now {r['kind']}."
                            + (" (It has a title set by a bot or owner; open the task to read it.)" if title else "")}}
                body = json.dumps(payload).encode()
                headers = {"content-type": "application/json", "webhook-id": msg_id, "webhook-timestamp": str(ts),
                           "webhook-signature": sign_webhook(ib.box.open(r["notify_secret"]) or "", msg_id, ts, body)}
                status, _ = await self._post(r["notify_url"], body, headers)
                ok = status is not None and 200 <= status < 300
            if ok:
                await ib.db.exec("UPDATE owner_alerts SET sent_at=:t WHERE id=:id", t=ib.now(), id=r["id"])
            else:
                await ib.db.exec("UPDATE owner_alerts SET attempts=attempts+1 WHERE id=:id", id=r["id"])
