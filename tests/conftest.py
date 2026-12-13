"""Tests run against a real Postgres and Redis (see README, "Running the tests").

TEST_DATABASE_URL and TEST_REDIS_URL point at a throwaway database and Redis db: every test empties them.
"""
import asyncio
import os
import sys

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot_inbox.accounts import Accounts  # noqa: E402
from bot_inbox.cache import Cache  # noqa: E402
from bot_inbox.config import Settings  # noqa: E402
from bot_inbox.db import Database  # noqa: E402
from bot_inbox.mailer import Mailer  # noqa: E402
from bot_inbox.models import metadata  # noqa: E402
from bot_inbox.service import Inbox  # noqa: E402

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://botinbox:botinbox@127.0.0.1:5433/botinbox_test")
TEST_REDIS = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6380/15")
TABLES = ", ".join(t.name for t in metadata.sorted_tables)


class Clock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture(scope="session", autouse=True)
def schema():
    async def go():
        eng = create_async_engine(TEST_DB)
        async with eng.begin() as c:
            await c.run_sync(metadata.drop_all)
            await c.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
            await c.run_sync(metadata.create_all)
        await eng.dispose()
    asyncio.run(go())


def make_settings() -> Settings:
    s = Settings()
    s.database_url = TEST_DB
    s.redis_url = TEST_REDIS
    s.secret_key = "test-secret-key-" + "x" * 40
    s.public_url = "http://127.0.0.1:8787"
    s.cookie_secure = False
    s.allow_private_webhooks = True
    s.wake_batch_seconds = 0
    s.wake_suppress_seconds = 300
    s.run_waker = False
    s.static_dir = os.path.join(os.path.dirname(__file__), "_no_static")
    return s


@pytest.fixture
def settings():
    return make_settings()


@pytest.fixture
def clock():
    return Clock()


async def reset_stores(settings):
    db = Database(settings.database_url)
    await db.exec(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    await db.close()
    cache = Cache(settings.redis_url)
    await cache.r.flushdb()
    await cache.close()


@pytest.fixture
async def env(settings, clock):
    await reset_stores(settings)
    db, cache = Database(settings.database_url), Cache(settings.redis_url)
    mailer = Mailer(settings)
    inbox = Inbox(db, cache, settings, now=clock)
    accounts = Accounts(db, cache, settings, mailer, now=clock)
    yield {"db": db, "cache": cache, "inbox": inbox, "accounts": accounts, "mailer": mailer}
    await cache.close()
    await db.close()


@pytest.fixture
def inbox(env):
    return env["inbox"]


@pytest.fixture
async def world(env):
    """Two people. Alice has a Grok team (lead + negotiator) and a Claude routine; Bob has a Duet poll bot."""
    acc, ib = env["accounts"], env["inbox"]
    t = await acc.register("alice@example.com", "alice", "correct horse battery")
    s = await acc.register("bob@example.com", "bob", "correct horse battery")
    await ib.create_team(t, "grok-team", "Grok's own team")
    lead, lead_tok, _ = await ib.create_bot(t, "grok-lead", "webhook", wake_url="http://hook/lead",
                                            team="grok-team", role="lead")
    neg, neg_tok, _ = await ib.create_bot(t, "grok-neg", "grok_automation", wake_url="http://hook/neg",
                                          team="grok-team", role="negotiator", external=True)
    claude, claude_tok, _ = await ib.create_bot(t, "claude", "claude_routine", wake_url="http://hook/claude",
                                                wake_secret="routine-token")
    duet, duet_tok, _ = await ib.create_bot(s, "duet", "poll", external=True)
    tokens = {"lead": lead_tok, "neg": neg_tok, "claude": claude_tok, "duet": duet_tok}
    bots = {k: await ib.auth_bot(v) for k, v in tokens.items()}
    return {"t": t, "s": s, **bots, "tokens": tokens}
