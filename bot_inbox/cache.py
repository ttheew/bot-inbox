"""Redis: a short-lived cache for token lookups and sessions, fixed-window rate limits, locks, and the
pub/sub signal that wakes bots waiting in wait_for_messages."""
from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any, AsyncIterator

import redis.asyncio as aioredis


class RateLimited(Exception):
    def __init__(self, message: str, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


class Cache:
    def __init__(self, url: str, prefix: str = "bi:"):
        self.r = aioredis.from_url(url, decode_responses=True)
        self.p = prefix

    async def close(self) -> None:
        await self.r.aclose()

    async def ping(self) -> bool:
        return bool(await self.r.ping())

    # ------------------------------------------------------------------ cache
    async def get_json(self, key: str) -> Any:
        v = await self.r.get(self.p + key)
        return json.loads(v) if v is not None else None

    async def set_json(self, key: str, value: Any, ttl: int) -> None:
        await self.r.set(self.p + key, json.dumps(value, default=str), ex=ttl)

    async def pop_json(self, key: str) -> Any:
        """Read and delete in one step, so a one-time value (an OAuth code) can be used only once."""
        v = await self.r.getdel(self.p + key)
        return json.loads(v) if v is not None else None

    async def delete(self, *keys: str) -> None:
        if keys:
            await self.r.delete(*[self.p + k for k in keys])

    # ------------------------------------------------------------------ rate limits
    async def hit(self, key: str, limit: int, window: int, message: str, cost: int = 1) -> int:
        """Count one use in a fixed window; raise RateLimited once the limit is passed."""
        k = f"{self.p}rl:{key}:{window}"
        pipe = self.r.pipeline()
        pipe.incrby(k, cost)
        pipe.expire(k, window, nx=True)
        pipe.ttl(k)
        n, _, ttl = await pipe.execute()
        if n > limit:
            raise RateLimited(message, max(1, int(ttl)))
        return n

    async def peek(self, key: str, window: int) -> int:
        v = await self.r.get(f"{self.p}rl:{key}:{window}")
        return int(v) if v else 0

    async def undo(self, key: str, window: int, cost: int = 1) -> None:
        await self.r.decrby(f"{self.p}rl:{key}:{window}", cost)

    # ------------------------------------------------------------------ locks and dedupe
    async def acquire(self, key: str, ttl: int) -> bool:
        return bool(await self.r.set(f"{self.p}lock:{key}", "1", nx=True, ex=ttl))

    async def release(self, key: str) -> None:
        await self.r.delete(f"{self.p}lock:{key}")

    async def once(self, key: str, ttl: int) -> bool:
        """True the first time a key is seen within ttl seconds (for deduplicating deliveries)."""
        return bool(await self.r.set(f"{self.p}once:{key}", "1", nx=True, ex=ttl))

    # ------------------------------------------------------------------ signals for long-polling bots
    async def publish(self, channel: str, message: str = "1") -> None:
        await self.r.publish(f"{self.p}ch:{channel}", message)

    @contextlib.asynccontextmanager
    async def listen(self, channel: str) -> AsyncIterator["Listener"]:
        """Subscribe before checking state, so a signal sent in between isn't missed."""
        ps = self.r.pubsub()
        await ps.subscribe(f"{self.p}ch:{channel}")
        try:
            yield Listener(ps)
        finally:
            with contextlib.suppress(Exception):
                await ps.unsubscribe()
            await ps.aclose()


class Listener:
    def __init__(self, ps: Any):
        self.ps = ps

    async def wait(self, timeout: float) -> bool:
        """True as soon as a signal arrives, False after timeout seconds."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while (left := deadline - loop.time()) > 0:
            msg = await self.ps.get_message(ignore_subscribe_messages=True, timeout=min(left, 5.0))
            if msg is not None:
                return True
        return False
