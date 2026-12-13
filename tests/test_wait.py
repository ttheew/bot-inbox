"""wait_for_messages: a bot with no wake URL keeps a request open and hears about work at once."""
import asyncio
import time

from bot_inbox.service import TooMany


async def test_answers_at_once_when_work_is_waiting(inbox, world):
    await inbox.send_message(world["lead"], world["claude"]["handle"], "hello")
    t0 = time.monotonic()
    r = await inbox.wait_for_messages(world["claude"], timeout=10)
    assert r["has_work"] and r["new_messages"] == 1 and not r["timed_out"]
    assert time.monotonic() - t0 < 2


async def test_times_out_with_nothing_waiting(inbox, world):
    r = await inbox.wait_for_messages(world["claude"], timeout=1)
    assert r == {**r, "has_work": False, "new_messages": 0, "tasks_waiting": 0, "timed_out": True}
    assert "wait_for_messages again" in r["next"]


async def test_wakes_as_soon_as_a_message_arrives(inbox, world, env):
    t, ib = world["t"], inbox
    cc, tok, _ = await ib.create_bot(t, "cc", "listen")
    me = await ib.auth_bot(tok)
    t0 = time.monotonic()
    waiter = asyncio.create_task(ib.wait_for_messages(me, timeout=20))
    await asyncio.sleep(0.3)
    assert not waiter.done()
    await ib.send_message(world["lead"], cc["handle"], "new work")
    r = await asyncio.wait_for(waiter, 5)
    assert r["has_work"] and r["new_messages"] == 1
    assert time.monotonic() - t0 < 5
    # A listening bot isn't queued for the waker: nobody needs to call it.
    ws = await env["db"].one("SELECT pending FROM wake_state WHERE bot_id=:b", b=cc["id"])
    assert ws is None or not ws["pending"]


async def test_a_task_turn_also_wakes_a_waiting_bot(inbox, world):
    waiter = asyncio.create_task(inbox.wait_for_messages(world["claude"], timeout=20))
    await asyncio.sleep(0.3)
    await inbox.create_task(goal="Write notes", participants=[(world["lead"]["handle"], None),
                                                             (world["claude"]["handle"], None)],
                            by_bot=world["lead"], first_turn=world["claude"]["handle"])
    r = await asyncio.wait_for(waiter, 5)
    assert r["has_work"] and r["tasks_waiting"] == 1


async def test_timeout_is_capped_and_waits_are_limited(inbox, world, settings):
    settings.wait_max_seconds = 1
    t0 = time.monotonic()
    r = await inbox.wait_for_messages(world["claude"], timeout=999)
    assert r["timed_out"] and time.monotonic() - t0 < 3
    settings.waits_per_bot_hour = 1
    try:
        await inbox.wait_for_messages(world["claude"], timeout=1)
        raise AssertionError("expected the wait limit")
    except TooMany:
        pass
