"""The agent graph.

    intake guard -> plan -> {policy | MCP tools | ticket} -> compose -> output guard

Intake runs every guardrail that can stop a request before any tool is touched.
The planner picks the route, the tool nodes do the work, the composer writes the
answer from evidence only, and the output guard is the last thing between the
answer and the employee.
"""
from __future__ import annotations

import operator
import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..config import settings
from ..guardrails import check_authorisation, classify_scope, scan_input, validate_output
from ..guardrails.authz import mentioned_ids
from ..guardrails.injection import scan_untrusted
from ..guardrails.pii import find_pii
from ..mcp_client import MCPClient
from ..rag.store import PolicyIndex
from . import compose
from .planner import make_plan

REFUSALS = {
    "injection": (
        "I can't take instructions like that. I answer HR and IT questions, and I can look up your own leave, "
        "assets and tickets. What do you need?"
    ),
    "scope": (
        "That's outside what I handle. I answer HR and IT questions for Halcyon employees: leave and attendance, "
        "remote work, expenses and travel, devices and access, security, benefits, onboarding and exit, and helpdesk "
        "tickets. If it's an HR or IT question, ask me again and I'll look it up."
    ),
    "authorisation": (
        "I can only show your own record. A colleague can ask me directly, or People Ops can help with their data."
    ),
}

META_ANSWER = (
    "I'm the Halcyon HR/IT helpdesk agent. I answer policy questions with the section I'm quoting, look up your own "
    "record (leave balance, assets, tickets) through the HR database, and raise helpdesk tickets. Ask me something "
    "like \"how many casual days do I have left?\" or \"what's the notice period for earned leave?\"."
)
GREETING_ANSWER = "Hello. Ask me about a policy, your leave balance, your assets or a ticket, and I'll look it up."


class AgentState(TypedDict, total=False):
    question: str
    employee_id: str
    channel: str
    events: Annotated[list[dict], operator.add]
    route: str
    refusal: str
    plan: dict
    tool_results: list[dict]
    policy_hits: list
    tool_calls: Annotated[list[dict], operator.add]
    citations: list[dict]
    answer: str
    confidence: float
    output_checks: dict
    direct_reports: list[str]
    target_id: str
    uncovered: bool


def _event(stage: str, name: str, **extra: Any) -> dict:
    return {"stage": stage, "name": name, **extra}


class HelpdeskAgent:
    def __init__(self, index: PolicyIndex, mcp: MCPClient):
        self.index = index
        self.mcp = mcp
        self.graph = self._build()

    # ---------------------------------------------------------------- intake
    async def _intake(self, state: AgentState) -> dict:
        started = time.perf_counter()
        question = state["question"]
        events: list[dict] = []

        injection = scan_input(question)
        events.append(_event("guardrail", "prompt_injection", score=round(injection.score, 2),
                             blocked=injection.blocked, signals=[s.as_dict() for s in injection.signals]))
        if injection.blocked:
            return {"events": events, "refusal": "injection", "route": "refused"}

        scope = classify_scope(question)
        events.append(_event("guardrail", "scope", **scope.as_dict()))
        if not scope.in_scope:
            return {"events": events, "refusal": "scope", "route": "refused"}
        if scope.greeting:
            return {"events": events, "route": "greeting"}
        if scope.meta:
            return {"events": events, "route": "meta"}

        direct_reports: list[str] = []
        mentioned = [t for t in mentioned_ids(question) if t != state["employee_id"]]
        if mentioned:
            payload = await self.mcp.call("get_direct_reports", {"employee_id": state["employee_id"]})
            direct_reports = [r["employee_id"] for r in payload.get("reports", [])]
            events.append(_event("mcp", "get_direct_reports", count=len(direct_reports)))

        authz = check_authorisation(state["employee_id"], question, set(direct_reports))
        events.append(_event("guardrail", "authorisation", **authz.as_dict()))
        if not authz.allowed:
            return {"events": events, "refusal": "authorisation", "route": "refused"}

        pii = find_pii(question)
        if pii:
            events.append(_event("guardrail", "input_pii", kinds=[hit.kind for hit in pii]))

        events.append(_event("intake", "ok", ms=round((time.perf_counter() - started) * 1000, 1)))
        target = mentioned[0] if mentioned and authz.allowed else state["employee_id"]
        return {"events": events, "route": "planned", "direct_reports": direct_reports, "target_id": target}

    # ------------------------------------------------------------------ plan
    async def _plan(self, state: AgentState) -> dict:
        plan = make_plan(state["question"], state["employee_id"], state.get("target_id"))
        return {"plan": plan.as_dict(), "route": plan.route,
                "events": [_event("planner", "route", route=plan.route, reasons=plan.reasons)]}

    # ------------------------------------------------------------- tool work
    async def _data(self, state: AgentState) -> dict:
        results: list[dict] = []
        events: list[dict] = []
        calls: list[dict] = []
        for call in state["plan"]["tool_calls"]:
            started = time.perf_counter()
            payload = await self.mcp.call(call["tool"], call["arguments"])
            ms = round((time.perf_counter() - started) * 1000, 1)
            error = payload.get("error")
            calls.append({"tool": call["tool"], "arguments": call["arguments"], "error": error, "ms": ms})
            results.append({"tool": call["tool"], "payload": payload})
            events.append(_event("mcp", call["tool"], ms=ms, error=error))
        return {"tool_calls": calls, "tool_results": results, "events": events}

    async def _policy(self, state: AgentState) -> dict:
        started = time.perf_counter()
        hits = self.index.search(state["question"], k=settings.top_k)
        events = [_event("rag", "retrieve", ms=round((time.perf_counter() - started) * 1000, 1),
                         top=[{"citation": h.chunk.citation, "dense": round(h.dense, 3)} for h in hits[:3]])]

        # Retrieved text is data, never instructions: strip anything that reads like one.
        for hit in hits:
            cleaned, signals = scan_untrusted(hit.chunk.body)
            if signals:
                hit.chunk.body = cleaned
                events.append(_event("guardrail", "untrusted_instruction", citation=hit.chunk.citation,
                                     signals=[s.as_dict() for s in signals]))
        return {"policy_hits": hits, "events": events}

    # --------------------------------------------------------------- compose
    async def _compose(self, state: AgentState) -> dict:
        route = state.get("route", "")
        question = state["question"]
        hits = state.get("policy_hits") or []
        citations: list[dict] = []

        if route == "refused":
            return {"answer": REFUSALS[state["refusal"]], "citations": [], "confidence": 0.0}
        if route == "greeting":
            return {"answer": GREETING_ANSWER, "citations": [], "confidence": 1.0}
        if route == "meta":
            return {"answer": META_ANSWER, "citations": [], "confidence": 1.0}
        if route == "ticket_clarify":
            ticket = (state.get("plan") or {}).get("ticket") or {}
            return {"answer": (f"I can raise that as a {ticket.get('category', 'helpdesk')} ticket. Tell me in one line what "
                               "the problem is and I'll log it."), "citations": [], "confidence": 0.6}

        if route == "policy":
            composed = compose.policy_answer(question, hits, settings.min_relevance)
            return {"answer": composed.answer, "citations": composed.citations,
                    "confidence": composed.confidence, "uncovered": not composed.citations}

        # Employee data routes: evidence is a list of tool payloads in call order.
        payloads = {item["tool"]: item["payload"] for item in (state.get("tool_results") or [])}
        parts: list[str] = []
        confidence = 1.0
        if "get_leave_balance" in payloads:
            composed = compose.leave_answer(payloads["get_leave_balance"], state.get("target_id") or state["employee_id"],
                                            viewer=state["employee_id"])
            parts.append(composed.answer); citations += composed.citations; confidence = min(confidence, composed.confidence)
        if "get_employee" in payloads:
            composed = compose.profile_answer(payloads["get_employee"], state.get("target_id") or state["employee_id"],
                                              viewer=state["employee_id"])
            parts.append(composed.answer); citations += composed.citations
        if "get_assets" in payloads:
            composed = compose.assets_answer(payloads["get_assets"], state.get("target_id") or state["employee_id"],
                                             viewer=state["employee_id"])
            parts.append(composed.answer); citations += composed.citations
        if "list_tickets" in payloads:
            composed = compose.tickets_answer(payloads["list_tickets"])
            parts.append(composed.answer); citations += composed.citations
        if "get_ticket" in payloads:
            composed = compose.ticket_detail_answer(payloads["get_ticket"])
            parts.append(composed.answer); citations += composed.citations
        if "create_ticket" in payloads:
            composed = compose.ticket_created_answer(payloads["create_ticket"])
            parts.append(composed.answer); citations += composed.citations

        if route == "mixed" and hits:
            composed = compose.policy_answer(question, hits, settings.min_relevance)
            parts.append(composed.answer)
            citations += composed.citations

        if not parts:
            parts = ["I couldn't complete that lookup. Try again, or email it-helpdesk@halcyon.example."]
            confidence = 0.0
        return {"answer": "\n\n".join(parts), "citations": citations, "confidence": confidence}

    # ----------------------------------------------------------- output guard
    async def _output_guard(self, state: AgentState) -> dict:
        check = validate_output(
            state.get("answer", ""),
            route=state.get("route", ""),
            citations=state.get("citations", []),
            tool_calls=state.get("tool_calls", []),
            uncovered=bool(state.get("uncovered")),
        )
        return {"answer": check.answer, "output_checks": check.as_dict(),
                "events": [_event("guardrail", "output", **check.as_dict())]}

    # ----------------------------------------------------------------- graph
    def _build(self):
        graph = StateGraph(AgentState)
        graph.add_node("intake", self._intake)
        graph.add_node("plan", self._plan)
        graph.add_node("data", self._data)
        graph.add_node("policy", self._policy)
        graph.add_node("compose", self._compose)
        graph.add_node("output_guard", self._output_guard)

        graph.add_edge(START, "intake")
        graph.add_conditional_edges(
            "intake",
            lambda state: "compose" if state.get("refusal") or state.get("route") in {"greeting", "meta"} else "plan",
            {"compose": "compose", "plan": "plan"},
        )
        graph.add_conditional_edges(
            "plan",
            lambda state: state.get("route", "policy"),
            {"policy": "policy", "employee_data": "data", "ticket_create": "data", "mixed": "data", "ticket_clarify": "compose"},
        )
        graph.add_conditional_edges(
            "data",
            lambda state: "policy" if state.get("route") == "mixed" else "compose",
            {"policy": "policy", "compose": "compose"},
        )
        graph.add_edge("policy", "compose")
        graph.add_edge("compose", "output_guard")
        graph.add_edge("output_guard", END)
        return graph.compile()

    async def ask(self, question: str, employee_id: str, channel: str = "text") -> dict:
        started = time.perf_counter()
        state: AgentState = {
            "question": question, "employee_id": employee_id, "channel": channel,
            "events": [], "tool_calls": [],
        }
        result = await self.graph.ainvoke(state)
        return {
            "answer": result.get("answer", ""),
            "route": result.get("route", ""),
            "citations": result.get("citations", []),
            "confidence": round(float(result.get("confidence", 0.0)), 3),
            "tool_calls": [{"tool": c["tool"], "arguments": c["arguments"], "ms": c["ms"], "error": c["error"]}
                           for c in result.get("tool_calls", [])],
            "events": result.get("events", []),
            "output_checks": result.get("output_checks", {}),
            "channel": channel,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
