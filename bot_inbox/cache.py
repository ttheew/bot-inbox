"""Redis: a short-lived cache for token lookups and sessions, fixed-window rate limits, and locks."""
from __future__ import annotations

import json
from typing import Any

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
