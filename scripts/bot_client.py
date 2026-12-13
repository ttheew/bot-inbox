"""A minimal MCP client that acts as one bot. Useful for testing a running inbox.

    python scripts/bot_client.py http://127.0.0.1:8787/mcp/ $BOT_TOKEN whoami
    python scripts/bot_client.py URL TOKEN send_message '{"to": "@you/claude", "body": "hi"}'
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from typing import Any

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client


class Bot:
    def __init__(self, url: str, token: str):
        self.url, self.token = url, token
        self._stack = contextlib.AsyncExitStack()
        self.session: ClientSession | None = None

    async def __aenter__(self) -> "Bot":
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {self.token}"}, timeout=30)
        await self._stack.enter_async_context(http)
        read, write = await self._stack.enter_async_context(streamable_http_client(self.url, http_client=http))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        return self

    async def __aexit__(self, *exc) -> None:
        await self._stack.aclose()

    async def call(self, tool: str, args: dict[str, Any] | None = None) -> Any:
        res = await self.session.call_tool(tool, args or {})
        text = "".join(getattr(c, "text", "") for c in res.content)
        if res.is_error:
            raise RuntimeError(text)
        if res.structured_content is not None:
            sc = res.structured_content
            return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
        return json.loads(text) if text.startswith(("{", "[")) else text


async def main() -> None:
    url, token, tool = sys.argv[1:4]
    args = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
    async with Bot(url, token) as bot:
        print(json.dumps(await bot.call(tool, args), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
