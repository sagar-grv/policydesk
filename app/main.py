"""HTTP surface: one chat endpoint, one health endpoint, and the static UI."""
from __future__ import annotations

import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent.graph import HelpdeskAgent
from .config import settings
from .mcp_client import MCPClient
from .rag.store import PolicyIndex

STATIC_DIR = Path(__file__).parent / "static"
MAX_QUESTION_CHARS = 500
RATE_LIMIT = 30          # requests
RATE_WINDOW_SECONDS = 60 # per client

_requests: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(client: str) -> bool:
    now = time.time()
    window = _requests[client]
    while window and now - window[0] > RATE_WINDOW_SECONDS:
        window.popleft()
    if len(window) >= RATE_LIMIT:
        return True
    window.append(now)
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.index = PolicyIndex.from_dir(settings.policies_dir)
    app.state.mcp = MCPClient()
    await app.state.mcp.connect()
    directory = await app.state.mcp.call("list_employees", {})
    app.state.employees = {row["employee_id"]: row for row in directory.get("employees", [])}
    app.state.agent = HelpdeskAgent(app.state.index, app.state.mcp)
    try:
        yield
    finally:
        await app.state.mcp.close()


app = FastAPI(title="PolicyDesk", version="1.0.0", lifespan=lifespan)


class ChatRequest(BaseModel):
    employee_id: str = Field(..., min_length=4, max_length=4)
    message: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    channel: str = Field("text", pattern="^(text|voice)$")


@app.get("/api/health")
async def health(request: Request) -> dict:
    index: PolicyIndex = request.app.state.index
    mcp: MCPClient = request.app.state.mcp
    db_ok = (await mcp.call("get_leave_balance", {"employee_id": "E102"})).get("found", False)
    return {
        "status": "ok" if db_ok else "degraded",
        "retrieval": {"backend": index.embedder.backend, "chunks": len(index.chunks)},
        "mcp": {"tools": mcp.tool_names, "postgres": db_ok},
        "llm": settings.llm_provider or "none (extractive composer)",
        "employees": len(getattr(request.app.state, "employees", {})),
    }


@app.get("/api/employees")
async def employees(request: Request) -> dict:
    return {"employees": list(getattr(request.app.state, "employees", {}).values())}


@app.post("/api/chat")
async def chat(payload: ChatRequest, request: Request) -> dict:
    client = request.client.host if request.client else "unknown"
    if _rate_limited(client):
        raise HTTPException(status_code=429, detail="Too many requests. Give it a minute.")
    if payload.employee_id not in request.app.state.employees:
        raise HTTPException(status_code=400, detail="Unknown employee. Pick one from the list.")
    result = await request.app.state.agent.ask(
        payload.message.strip(), payload.employee_id, channel=payload.channel
    )
    result["employee_id"] = payload.employee_id
    return result


@app.get("/")
async def index_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
