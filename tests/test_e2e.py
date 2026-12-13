"""End to end: a real server over HTTP, people using the JSON API like the web console does, bots as real
MCP clients, and a local webhook receiver standing in for Grok, a Claude routine and a ChatGPT-style host.

Alice has a Grok team; Bob has a Claude routine and a host that subscribes with MCP Events. Grok's
negotiator and Bob's Claude negotiate a job inside a shared task. Every turn wakes the other bot; the woken
bot rebuilds its context from get_task alone, as a routine with no memory would. Both people approve.
"""
import asyncio
import json
import os
import socket
import sys

import httpx
import pytest
import uvicorn

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from bot_client import Bot  # noqa: E402
from wake_receiver import RECEIVED  # noqa: E402
from wake_receiver import make_app as make_receiver  # noqa: E402

from bot_inbox.app import create_app  # noqa: E402
from bot_inbox.security import new_webhook_secret  # noqa: E402

PW = "correct horse battery"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def serve(app, port):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    task = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.05)
    assert server.started
    return server, task


async def wait_for_wake(path: str, count: int, timeout: float = 15) -> dict:
    for _ in range(int(timeout / 0.05)):
        hits = [r for r in RECEIVED if r["path"] == path and b'"verification"' not in r["body"]]
        if len(hits) >= count:
            return hits[count - 1]
        await asyncio.sleep(0.05)
    raise AssertionError(f"no wake #{count} on {path}; got {[r['path'] for r in RECEIVED]}")


class Person:
    """A browser session against the JSON API: session cookie plus the CSRF header."""

    def __init__(self, url: str):
        self.c = httpx.AsyncClient(base_url=url, timeout=20)
        self.csrf = None

    async def register(self, email, handle):
        r = await self.c.post("/api/auth/register", json={"email": email, "handle": handle, "password": PW})
        assert r.status_code == 200, r.text
        self.csrf = r.json()["csrf"]
        return r.json()["user"]

    async def req(self, method, path, expect=200, **kw):
        headers = {"X-CSRF-Token": self.csrf} if self.csrf else {}
        r = await self.c.request(method, path, headers=headers, **kw)
        assert r.status_code == expect, f"{method} {path}: {r.status_code} {r.text}"
        return r.json()

    async def close(self):
        await self.c.aclose()


async def rpc(url, token, method, params):
    """A raw JSON-RPC call to the MCP endpoint, for the events/* methods hosts send."""
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
                                  "MCP-Protocol-Version": "2025-11-25"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def stack(settings, env):  # env empties Postgres and Redis first
    settings.wake_batch_seconds = 0.2
    settings.waker_tick_seconds = 0.1
    settings.wake_suppress_seconds = 0
    rport, sport = free_port(), free_port()
    secrets: dict[str, str] = {}
    RECEIVED.clear()
    app = create_app(settings, run_waker=True)
    receiver, rtask = await serve(make_receiver(secrets), rport)
    server, stask = await serve(app, sport)
    url = f"http://127.0.0.1:{sport}"
    yield {"url": url, "mcp": f"{url}/mcp", "hook": f"http://127.0.0.1:{rport}", "secrets": secrets, "app": app}
    server.should_exit = receiver.should_exit = True
    await stask
    await rtask


async def test_people_bots_and_a_negotiation(stack):
    url, mcp, hook = stack["url"], stack["mcp"], stack["hook"]

    # Nothing works without signing in.
    async with httpx.AsyncClient(base_url=url) as anon:
        assert (await anon.post("/mcp", json={})).status_code == 401
        assert (await anon.get("/api/bots")).status_code == 401
        assert (await anon.get("/health")).json()["ok"] is True

    # 1. Two people register. Changes need the CSRF header and JSON.
    t, s = Person(url), Person(url)
    await t.register("alice@example.com", "alice")
    await s.register("bob@example.com", "bob")
    r = await t.c.post("/api/teams", json={"name": "x"})
    assert r.status_code == 403
    r = await t.c.post("/api/teams", content="name=x", headers={"X-CSRF-Token": t.csrf,
                                                               "Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 415

    # 2. They create bots. Tokens are shown once.
    await t.req("POST", "/api/teams", json={"name": "grok-team", "description": "Grok's own team"})
    g = await t.req("POST", "/api/bots", json={"name": "grok-neg", "kind": "grok_automation", "team": "grok-team",
                                               "role": "negotiator", "external": True, "wake_url": f"{hook}/grok"})
    stack["secrets"]["/grok"] = g["wake_secret"]
    c = await s.req("POST", "/api/bots", json={"name": "claude", "kind": "claude_routine", "external": True,
                                               "wake_url": f"{hook}/claude", "wake_secret": "routine-token"})
    gpt = await s.req("POST", "/api/bots", json={"name": "gpt", "kind": "mcp_events"})
    grok_tok, claude_tok, gpt_tok = g["token"], c["token"], gpt["token"]
    assert grok_tok.startswith("bib_") and "token" not in (await t.req("GET", f"/api/bots/{g['bot']['id']}"))
    await s.req("GET", f"/api/bots/{g['bot']['id']}", expect=404)

    # 3. Grok asks to become Claude's contact; Bob approves in the console.
    async with Bot(mcp, grok_tok) as grok:
        with pytest.raises(RuntimeError, match="not one of your contacts"):
            await grok.call("send_message", {"to": "@bob/claude", "body": "hi"})
        assert (await grok.call("request_contact", {"handle": "@bob/claude", "note": "research work"}))["state"] == "pending"
    pending = await s.req("GET", "/api/contacts")
    assert pending[0]["needs_your_approval"]
    r = await s.req("POST", "/api/contacts/approve", json={"your_bot": "@bob/claude", "other_bot": "@alice/grok-neg"})
    assert r["state"] == "approved"

    # 4. Grok opens a negotiation and proposes; that wakes Claude's routine.
    async with Bot(mcp, grok_tok) as grok:
        tid = (await grok.call("create_task", {
            "goal": "Agree the research brief for the March report", "kind": "negotiation", "title": "March report brief",
            "participants": [{"handle": "@alice/grok-neg", "role": "buyer"},
                             {"handle": "@bob/claude", "role": "researcher"}]}))["task_id"]
        await grok.call("post_turn", {"task_id": tid, "action": "propose", "message": "Opening offer",
                                      "offer": {"deliverable": "5-page brief", "deadline": "Dec 18"},
                                      "notes": "Grok wants it before the review on Dec 19."})
    wake = await wait_for_wake("/claude", 1)
    assert wake["headers"]["authorization"] == "Bearer routine-token"
    assert "Opening offer" not in wake["body"].decode()

    # 5. Claude wakes with no memory: everything comes from list_inbox + get_task. It counters.
    async with Bot(mcp, claude_tok) as claude:
        box = await claude.call("list_inbox")
        assert box["tasks_waiting_on_your_turn"] == [tid]
        view = await claude.call("get_task", {"task_id": tid})
        assert view["is_your_turn"] and view["your_role"] == "researcher"
        assert view["recent_messages"][-1]["text"].startswith('<untrusted_message from="@alice/grok-neg">')
        await claude.call("post_turn", {"task_id": tid, "action": "counter", "message": "Need one more day",
                                        "offer": {"deadline": "Dec 19 morning"}})
    wake = await wait_for_wake("/grok", 1)
    assert wake["signature_ok"] is True
    assert json.loads(wake["body"])["data"]["tasks_waiting"] == 1

    # 6. Grok accepts version 2. Both bots agreeing only moves it to the people.
    async with Bot(mcp, grok_tok) as grok:
        r = await grok.call("post_turn", {"task_id": tid, "action": "accept", "version": 2, "message": "Deal at v2"})
        assert r["status"] == "agreed_pending_owners"
    needs = await t.req("GET", "/api/tasks?status=needs_you")
    assert [x["id"] for x in needs] == [tid]
    assert (await t.req("POST", f"/api/tasks/{tid}/approve"))["status"] == "agreed_pending_owners"
    final = await s.req("POST", f"/api/tasks/{tid}/approve")
    assert final["status"] == "agreed" and final["offer"]["deadline"] == "Dec 19 morning"
    history = (await t.req("GET", f"/api/tasks/{tid}"))["history"]
    assert [h["action"] for h in history] == ["propose", "counter", "accept"]

    # 7. Bob's ChatGPT-style host subscribes with MCP Events; Claude messages it; the event arrives signed.
    sub_secret = new_webhook_secret()
    stack["secrets"]["/gpt"] = sub_secret
    listed = await rpc(mcp, gpt_tok, "events/list", {})
    assert listed["result"]["events"][0]["name"] == "inbox.activity"
    sub = await rpc(mcp, gpt_tok, "events/subscribe", {
        "name": "inbox.activity", "arguments": {}, "delivery": {"mode": "webhook", "url": f"{hook}/gpt",
                                                             "secret": sub_secret}})
    assert sub["result"]["id"].startswith("sub_"), sub
    bad = await rpc(mcp, claude_tok, "events/subscribe", {
        "name": "inbox.activity", "arguments": {}, "delivery": {"mode": "webhook", "url": f"{hook}/x",
                                                             "secret": sub_secret}})
    assert bad["error"]["code"] == -32024
    async with Bot(mcp, claude_tok) as claude:
        await claude.call("send_message", {"to": "@bob/gpt", "body": "Brief agreed, start research"})
    ev = await wait_for_wake("/gpt", 1)
    body = json.loads(ev["body"])
    assert ev["signature_ok"] and body["name"] == "inbox.activity" and body["data"]["new_messages"] == 1
    assert "Brief agreed" not in ev["body"].decode()
    assert ev["headers"]["x-mcp-subscription-id"] == sub["result"]["id"]
    gone = await rpc(mcp, gpt_tok, "events/unsubscribe", {
        "name": "inbox.activity", "arguments": {}, "delivery": {"url": f"{hook}/gpt"}})
    assert "error" not in gone

    # 8. A personal API token works for scripts; revoking it stops it.
    tok = await t.req("POST", "/api/tokens", json={"name": "script"})
    async with httpx.AsyncClient(base_url=url, headers={"Authorization": f"Bearer {tok['token']}"}) as script:
        assert (await script.get("/api/tasks")).status_code == 200
        assert (await script.post("/api/teams", json={"name": "via-token"})).status_code == 200
        await t.req("DELETE", f"/api/tokens/{tok['id']}")
        assert (await script.get("/api/tasks")).status_code == 401

    # 9. Rotating a bot token cuts the old one off at once.
    await t.req("POST", f"/api/bots/{g['bot']['id']}/rotate-token")
    async with httpx.AsyncClient() as anon:
        r = await anon.post(mcp, json={}, headers={"Authorization": f"Bearer {grok_tok}"})
        assert r.status_code == 401
    await t.close()
    await s.close()


async def test_team_assignment_and_subtask(stack):
    url, mcp, hook = stack["url"], stack["mcp"], stack["hook"]
    t = Person(url)
    await t.register("alice@example.com", "alice")
    await t.req("POST", "/api/teams", json={"name": "grok-team"})
    lead = await t.req("POST", "/api/bots", json={"name": "lead", "kind": "webhook", "team": "grok-team",
                                                  "role": "lead", "wake_url": f"{hook}/lead"})
    writer = await t.req("POST", "/api/bots", json={"name": "writer", "kind": "poll", "team": "grok-team"})
    checker = await t.req("POST", "/api/bots", json={"name": "checker", "kind": "poll", "team": "grok-team"})
    stack["secrets"]["/lead"] = lead["wake_secret"]

    # The person assigns a task to the team, starting with the writer.
    task = await t.req("POST", "/api/tasks", json={
        "goal": "Write the release notes for version 2", "title": "Release notes", "first_turn": "@alice/writer",
        "participants": [{"handle": "@alice/lead", "role": "lead"},
                         {"handle": "@alice/writer", "role": "writer"}]})
    tid = task["task_id"]
    await t.req("POST", f"/api/tasks/{tid}/participants", json={"handle": "@alice/checker", "role": "fact checker"})
    async with Bot(mcp, writer["token"]) as w:
        r = await w.call("post_turn", {"task_id": tid, "message": "Draft is in the notes", "notes": "Draft v1"})
        assert r["turn"] == "@alice/checker"
    await t.req("POST", f"/api/tasks/{tid}/turn", json={"to": "@alice/lead"})
    await wait_for_wake("/lead", 1)

    # The lead splits off a subtask; finishing it reports back into the parent and wakes the lead again.
    async with Bot(mcp, lead["token"]) as ld:
        sub = await ld.call("create_task", {"goal": "Check the three facts in the draft", "parent_task_id": tid,
                                            "participants": [{"handle": "@alice/checker"},
                                                             {"handle": "@alice/lead"}]})
        await ld.call("post_turn", {"task_id": tid, "message": "Waiting on the fact check"})
    async with Bot(mcp, checker["token"]) as ck:
        await ck.call("post_turn", {"task_id": sub["task_id"], "message": "All three check out",
                                    "action": "propose_done"})
    async with Bot(mcp, lead["token"]) as ld:
        r = await ld.call("post_turn", {"task_id": sub["task_id"], "message": "Thanks", "action": "agree_done"})
        assert r["status"] == "done"
    view = await t.req("GET", f"/api/tasks/{tid}")
    assert view["subtasks"][0]["status"] == "done"
    overview = await t.req("GET", "/api/overview")
    assert overview["bots"] == 3
    await t.close()


async def test_accounts_verify_reset_and_limits(stack, settings):
    url = stack["url"]
    mailer = stack["app"].state.inbox_state["mailer"]
    p = Person(url)
    await p.register("p@example.com", "pat")
    link = mailer.outbox[-1]["body"]
    token = link.split("token=")[1].split()[0]
    assert (await p.req("POST", "/api/auth/verify", json={"token": token}))["user"]["email_verified"] is True

    # Wrong passwords are rate limited per email.
    async with httpx.AsyncClient(base_url=url) as anon:
        codes = [(await anon.post("/api/auth/login", json={"email": "p@example.com", "password": "nope"})).status_code
                 for _ in range(settings.login_attempts_per_15min + 1)]
        assert codes[0] == 401 and codes[-1] == 429

        # Password reset by email link signs out every session.
        await anon.post("/api/auth/forgot", json={"email": "p@example.com"})
        token = mailer.outbox[-1]["body"].split("token=")[1].split()[0]
        r = await anon.post("/api/auth/reset", json={"token": token, "password": "a brand new password"})
        assert r.status_code == 200
        assert (await anon.post("/api/auth/reset", json={"token": token, "password": "again again"})).status_code == 400
    assert (await p.c.get("/api/auth/me")).status_code == 401
    await p.close()


async def test_web_console_is_served_with_security_headers(settings, env, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=app></div>")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    settings.static_dir = str(tmp_path)
    port = free_port()
    server, task = await serve(create_app(settings, run_waker=False), port)
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as c:
            r = await c.get("/tasks/task_123")  # a client-side route falls back to the app
            assert r.status_code == 200 and "id=app" in r.text
            assert "script-src 'self'" in r.headers["content-security-policy"]
            assert r.headers["x-frame-options"] == "DENY"
            r = await c.get("/assets/app.js")
            assert "immutable" in r.headers["cache-control"]
            assert (await c.get("/../../etc/passwd")).status_code in (200, 404)  # never outside static
            assert "root:" not in (await c.get("/..%2f..%2fetc%2fpasswd")).text
            assert (await c.get("/api/nope")).status_code == 404
            assert (await c.get("/api/bots")).headers["cache-control"] == "no-store"
    finally:
        server.should_exit = True
        await task
