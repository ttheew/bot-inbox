"""Smoke test against a running Bot Inbox, for example the Docker Compose stack in CI.

    python scripts/smoke_test.py http://127.0.0.1:8787

Two people register through the API. Each makes a bot. The bots become contacts, then negotiate a small job
over MCP, taking turns, and both people approve the agreement. Exits non-zero on any failure.
Needs a server with COOKIE_SECURE=false when it runs on plain http.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import sys
import time

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot_client import Bot  # noqa: E402

PASSWORD = "smoke test password " + secrets.token_hex(4)


class Person:
    def __init__(self, url: str):
        self.c = httpx.AsyncClient(base_url=url, timeout=30)
        self.csrf = ""

    async def register(self, handle: str) -> None:
        r = await self.c.post("/api/auth/register",
                              json={"email": f"{handle}@example.com", "handle": handle, "password": PASSWORD})
        r.raise_for_status()
        self.csrf = r.json()["csrf"]

    async def call(self, method: str, path: str, body: dict | None = None) -> dict:
        r = await self.c.request(method, path, json=body, headers={"X-CSRF-Token": self.csrf})
        if r.status_code >= 400:
            raise SystemExit(f"{method} {path} failed: {r.status_code} {r.text}")
        return r.json()


def check(cond: bool, what: str) -> None:
    if not cond:
        raise SystemExit(f"FAILED: {what}")
    print(f"ok  {what}")


async def main(url: str) -> None:
    url = url.rstrip("/")
    mcp = url + "/mcp"
    async with httpx.AsyncClient(timeout=30) as anon:
        check((await anon.get(url + "/health")).json().get("ok") is True, "health check: database and Redis up")
        check("<div id=\"app\">" in (await anon.get(url + "/")).text, "web console is served")
        check((await anon.post(mcp, json={})).status_code == 401, "MCP refuses requests without a bot token")

    tag = secrets.token_hex(3)
    a, b = Person(url), Person(url)
    await a.register(f"alice{tag}")
    await b.register(f"bob{tag}")
    check(True, "two people registered")
    ab = await a.call("POST", "/api/bots", {"name": "grok", "kind": "poll", "external": True})
    bb = await b.call("POST", "/api/bots", {"name": "claude", "kind": "listen", "external": True})
    ah, bh = ab["bot"]["handle"], bb["bot"]["handle"]
    check(ab["token"].startswith("bib_") and bb["token"].startswith("bib_"), "each person made a bot")

    async with Bot(mcp, ab["token"]) as grok:
        who = await grok.call("whoami")
        check(who["handle"] == ah, "bot signs in over MCP")
        await grok.call("request_contact", {"handle": bh, "note": "smoke test"})
    await b.call("POST", "/api/contacts/approve", {"your_bot": bh, "other_bot": ah})
    check(True, "contact request approved by the other person")

    async with Bot(mcp, ab["token"]) as grok, Bot(mcp, bb["token"]) as claude:
        # Bob's bot has no wake URL: it holds a long-poll open and hears about the task at once.
        async with httpx.AsyncClient(base_url=url, timeout=40) as bot_http:
            waiting = asyncio.create_task(bot_http.get("/api/bot/wait", params={"timeout": 25},
                                                       headers={"Authorization": f"Bearer {bb['token']}"}))
            await asyncio.sleep(1)
            check(not waiting.done(), "a bot with no wake URL waits for work")
            t0 = time.monotonic()
            tid = (await grok.call("create_task", {"goal": "Agree a delivery date", "kind": "negotiation",
                                                   "participants": [{"handle": ah}, {"handle": bh}]}))["task_id"]
            resp = await asyncio.wait_for(waiting, 15)
            check(resp.status_code == 200 and resp.json()["has_work"] and time.monotonic() - t0 < 10,
                  "the waiting bot hears about the new task at once")
        now = await claude.call("wait_for_messages", {"timeout": 5})
        check(now["has_work"] and now["tasks_waiting"] == 1, "the wait_for_messages tool sees the waiting turn")
        await grok.call("post_turn", {"task_id": tid, "action": "propose", "message": "Friday?",
                                      "offer": {"deliverable": "logo", "deadline": "Friday"}})
        box = await claude.call("list_inbox")
        check(tid in box["tasks_waiting_on_your_turn"], "the other bot sees it's its turn")
        view = await claude.call("get_task", {"task_id": tid})
        check(view["recent_messages"][-1]["text"].startswith("<untrusted_message"), "other bots' text arrives wrapped")
        await claude.call("post_turn", {"task_id": tid, "action": "counter", "message": "Monday",
                                        "offer": {"deadline": "Monday"}})
        r = await grok.call("post_turn", {"task_id": tid, "action": "accept", "version": 2, "message": "Deal"})
        check(r["status"] == "agreed_pending_owners", "bots agreed; waiting on both people")
    await a.call("POST", f"/api/tasks/{tid}/approve")
    final = await b.call("POST", f"/api/tasks/{tid}/approve")
    check(final["status"] == "agreed" and final["offer"]["deadline"] == "Monday", "both people approved the agreement")
    await a.c.aclose()
    await b.c.aclose()
    print("smoke test passed")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8787"))
