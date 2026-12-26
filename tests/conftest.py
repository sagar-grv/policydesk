import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk")


def _database_ready() -> bool:
    try:
        import psycopg

        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=3) as conn, conn.cursor() as cur:
            cur.execute("select count(*) from employees")
            return cur.fetchone()[0] > 0
    except Exception:
        return False


DATABASE_READY = _database_ready()


# One event loop for the whole session: the MCP session is bound to the loop that
# created it, so every test must run its coroutines on that same loop.
EVENT_LOOP = asyncio.new_event_loop()


@pytest.fixture(scope="session")
def run():
    def _run(coro):
        return EVENT_LOOP.run_until_complete(coro)

    return _run


@pytest.fixture(scope="session")
def agent(run):
    if not DATABASE_READY:
        pytest.skip("no Postgres with the demo schema; run docker compose up db and scripts/init_db.py")

    from app.agent.graph import HelpdeskAgent
    from app.mcp_client import MCPClient

    global _INDEX
    if _INDEX is None:
        _INDEX = _build_index()

    async def build():
        index = _INDEX
        mcp = MCPClient()
        await mcp.connect()
        return HelpdeskAgent(index, mcp), mcp

    built, mcp = run(build())
    yield built
    # The MCP session's task group must be closed from the task that opened it, so
    # it is left to process exit here rather than closed from a different task.
    EVENT_LOOP.close()


def _build_index():
    from app.config import settings
    from app.rag.store import PolicyIndex

    return PolicyIndex.from_dir(settings.policies_dir)


_INDEX = None


@pytest.fixture(scope="session")
def index():
    """One index for the whole session: the embedding model is the heaviest thing in the suite."""
    global _INDEX
    if _INDEX is None:
        _INDEX = _build_index()
    return _INDEX
