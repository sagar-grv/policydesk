"""MCP client: the only path from the agent to Postgres.

The server is a separate process speaking MCP over stdio. Keeping it in its own
process is deliberate: the agent gets a small, named tool surface instead of a
database connection, and the same server can be pointed at a different database
without touching the agent.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sys
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import ROOT, settings


class MCPClient:
    def __init__(self, database_url: str | None = None, timeout: float | None = None):
        self.database_url = database_url or settings.database_url
        self.timeout = timeout or settings.mcp_timeout_seconds
        self._stack: contextlib.AsyncExitStack | None = None
        self._session: ClientSession | None = None
        self._lock = asyncio.Lock()
        self._tool_names: list[str] = []

    async def connect(self) -> None:
        async with self._lock:
            if self._session is not None:
                return
            stack = contextlib.AsyncExitStack()
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_server.server"],
                env={**os.environ, "DATABASE_URL": self.database_url, "PYTHONPATH": str(ROOT)},
            )
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._stack, self._session = stack, session
            tools = await session.list_tools()
            self._tool_names = [tool.name for tool in tools.tools]

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
        self._stack, self._session = None, None

    @property
    def tool_names(self) -> list[str]:
        return list(self._tool_names)

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict:
        """Call one MCP tool and return its JSON payload, with the raw text kept for the audit trail."""
        last_error: str | None = None
        for attempt in range(2):
            try:
                await self.connect()
                assert self._session is not None
                result = await asyncio.wait_for(self._session.call_tool(tool, arguments), timeout=self.timeout)
                text = "".join(
                    block.text for block in result.content if getattr(block, "text", None) is not None
                ).strip()
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    payload = {"text": text}
                if getattr(result, "is_error", False) or getattr(result, "isError", False):
                    payload = {"error": payload.get("error") or text or "tool call failed"}
                return payload
            except Exception as exc:  # server crash or timeout: reconnect once, then report
                last_error = f"{type(exc).__name__}: {exc}"
                await self.close()
                if attempt == 1:
                    break
                await asyncio.sleep(0.2)
        return {"error": last_error or "tool call failed"}
