"""A thin async layer over SQLAlchemy Core: named-parameter SQL, rows as dicts, explicit transactions."""
from __future__ import annotations

import contextlib
import logging
from typing import Any, AsyncIterator, Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

log = logging.getLogger("bot_inbox.db")


class Q:
    """Query helper bound to one connection (and so to one transaction)."""

    def __init__(self, conn: AsyncConnection):
        self.conn = conn
        # Run once the transaction has committed (for example, telling waiting bots that work arrived).
        self.after_commit: dict[str, Callable[[], Awaitable[None]]] = {}

    async def one(self, sql: str, **p: Any) -> dict[str, Any] | None:
        res = await self.conn.execute(text(sql), p)
        row = res.mappings().first()
        return dict(row) if row is not None else None

    async def all(self, sql: str, **p: Any) -> list[dict[str, Any]]:
        res = await self.conn.execute(text(sql), p)
        return [dict(r) for r in res.mappings().all()]

    async def val(self, sql: str, **p: Any) -> Any:
        res = await self.conn.execute(text(sql), p)
        return res.scalar()

    async def exec(self, sql: str, **p: Any) -> int:
        res = await self.conn.execute(text(sql), p)
        return res.rowcount


class Database:
    def __init__(self, url: str, **engine_kw: Any):
        engine_kw.setdefault("pool_pre_ping", True)
        engine_kw.setdefault("pool_size", 10)
        engine_kw.setdefault("max_overflow", 20)
        self.engine: AsyncEngine = create_async_engine(url, **engine_kw)

    @contextlib.asynccontextmanager
    async def tx(self) -> AsyncIterator[Q]:
        async with self.engine.begin() as conn:
            q = Q(conn)
            yield q
        for name, fn in q.after_commit.items():
            try:
                await fn()
            except Exception:
                log.exception("after-commit hook %s failed", name)

    async def one(self, sql: str, **p: Any) -> dict[str, Any] | None:
        async with self.tx() as q:
            return await q.one(sql, **p)

    async def all(self, sql: str, **p: Any) -> list[dict[str, Any]]:
        async with self.tx() as q:
            return await q.all(sql, **p)

    async def val(self, sql: str, **p: Any) -> Any:
        async with self.tx() as q:
            return await q.val(sql, **p)

    async def exec(self, sql: str, **p: Any) -> int:
        async with self.tx() as q:
            return await q.exec(sql, **p)

    async def close(self) -> None:
        await self.engine.dispose()
