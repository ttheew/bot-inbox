import json

import httpx

from bot_inbox.security import verify_webhook
from bot_inbox.waker import Waker

LEAD, CLAUDE = "@alice/grok-lead", "@alice/claude"


class Recorder:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return httpx.Response(self.status)


def make_waker(inbox, settings, rec):
    return Waker(inbox, settings, http=httpx.AsyncClient(transport=httpx.MockTransport(rec)))


async def test_webhook_wake_is_signed_and_has_no_sender_text(inbox, world, settings):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["claude"], LEAD, "SECRET PROMPT INJECTION")
    await w.tick()
    assert len(rec.calls) == 1
    req = rec.calls[0]
    assert str(req.url) == "http://hook/lead"
    assert b"SECRET" not in req.content
    assert json.loads(req.content)["data"]["new_messages"] == 1
    secret = await inbox.reveal_wake_secret(world["t"], world["lead"]["id"])
    assert verify_webhook(secret, dict(req.headers), req.content, now=inbox.now())


async def test_claude_routine_wake_uses_bearer_and_text(inbox, world, settings):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["lead"], CLAUDE, "hi")
    await w.tick()
    req = rec.calls[0]
    assert req.headers["authorization"] == "Bearer routine-token"
    assert req.headers["anthropic-version"] == "2023-06-01"  # the fire endpoint returns 400 without it
    assert req.headers["content-type"] == "application/json"
    assert "list_inbox" in json.loads(req.content)["text"]


async def test_claude_routine_extra_headers_can_override_version(inbox, world, settings):
    await inbox.update_bot(world["t"], world["claude"]["id"],
                           wake_headers={"anthropic-version": "2026-10-21",
                                         "anthropic-beta": "experimental-cc-routine-2026-04-01"})
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["lead"], CLAUDE, "hi")
    await w.tick()
    req = rec.calls[0]
    assert req.headers["anthropic-version"] == "2026-10-21"
    assert req.headers["anthropic-beta"] == "experimental-cc-routine-2026-04-01"
    assert req.headers["authorization"] == "Bearer routine-token"


async def test_webhook_wake_has_no_anthropic_version(inbox, world, settings):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["claude"], LEAD, "hi")
    await w.tick()
    assert "anthropic-version" not in rec.calls[0].headers


async def test_batching_and_repeat_suppression(inbox, world, settings, clock):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    for i in range(3):
        await inbox.send_message(world["lead"], CLAUDE, f"m{i}")
    await w.tick()
    assert len(rec.calls) == 1
    await inbox.send_message(world["lead"], CLAUDE, "m3")
    await w.tick()
    assert len(rec.calls) == 1  # not read since the last wake, so held back
    clock.advance(10)
    await inbox.list_inbox(world["claude"])
    await inbox.send_message(world["lead"], CLAUDE, "m4")
    await w.tick()
    assert len(rec.calls) == 2


async def test_two_workers_never_double_wake(inbox, world, settings):
    rec = Recorder()
    w1, w2 = make_waker(inbox, settings, rec), make_waker(inbox, settings, rec)
    await inbox.send_message(world["lead"], CLAUDE, "hi")
    import asyncio
    await asyncio.gather(w1.tick(), w2.tick())
    assert len(rec.calls) == 1


async def test_poll_bots_are_never_woken(inbox, world, settings):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.request_contact(world["neg"], "@bob/duet")
    await inbox.owner_decide_contact(world["s"], "@bob/duet", "@alice/grok-neg", True)
    await inbox.send_message(world["neg"], "@bob/duet", "hi")
    await w.tick()
    assert rec.calls == []


async def test_retries_reuse_event_id_then_mark_failing(inbox, world, settings, clock, env):
    settings.wake_max_attempts = 3
    rec = Recorder(status=500)
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["claude"], LEAD, "hi")
    for _ in range(5):
        await w.tick()
        clock.advance(1000)
    ids = {r.headers["webhook-id"] for r in rec.calls}
    assert len(rec.calls) == 3 and len(ids) == 1
    assert await env["db"].val("SELECT status FROM bots WHERE id=:i", i=world["lead"]["id"]) == "wake_failing"


async def test_gone_endpoint_stops_wakes(inbox, world, settings, env):
    rec = Recorder(status=410)
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["claude"], LEAD, "hi")
    await w.tick()
    assert await env["db"].val("SELECT status FROM bots WHERE id=:i", i=world["lead"]["id"]) == "wake_gone"


async def test_daily_wake_budget(inbox, world, settings, clock, env):
    await inbox.update_bot(world["t"], world["claude"]["id"], wakes_per_day=1)
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    await inbox.send_message(world["lead"], CLAUDE, "1")
    await w.tick()
    clock.advance(400)
    await inbox.list_inbox(world["claude"])
    await inbox.send_message(world["lead"], CLAUDE, "2")
    await w.tick()
    assert len(rec.calls) == 1
    err = await env["db"].val("SELECT last_error FROM wake_state WHERE bot_id=:i", i=world["claude"]["id"])
    assert "budget" in err


async def test_task_turn_wakes_next_bot(inbox, world, settings):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    tid = (await inbox.create_task(goal="g", by_owner=world["t"], participants=[(CLAUDE, None), (LEAD, None)]))["task_id"]
    await w.tick()
    assert str(rec.calls[-1].url) == "http://hook/claude"
    await inbox.get_task(world["claude"], tid)
    await inbox.post_turn(world["claude"], tid, "your go")
    await w.tick()
    assert str(rec.calls[-1].url) == "http://hook/lead"
    assert json.loads(rec.calls[-1].content)["data"]["tasks_waiting"] == 1


async def test_owner_alert_is_signed(inbox, world, settings, env):
    rec = Recorder()
    w = make_waker(inbox, settings, rec)
    row, secret = await env["accounts"].update_profile(world["t"], None, "http://hook/owner")
    tid = (await inbox.create_task(goal="g", by_owner=world["t"], checkin_every=1,
                                   participants=[(LEAD, None), (CLAUDE, None)]))["task_id"]
    await inbox.post_turn(world["lead"], tid, "one turn")
    await w.tick()
    alerts = [r for r in rec.calls if str(r.url) == "http://hook/owner"]
    assert alerts and verify_webhook(secret, dict(alerts[0].headers), alerts[0].content, now=inbox.now())
    data = json.loads(alerts[0].content)["data"]
    assert data["task_id"] == tid and data["url"].endswith(f"/tasks/{tid}")
