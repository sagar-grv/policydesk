"""Intent routing.

The router is deterministic. Given a question and the signed-in employee it
decides which tools to call: policy retrieval, MCP lookups, or a ticket. It is
intentionally not an LLM call: routing is the part where a wrong guess costs the
employee trust, so it is rule-based, explainable and covered by tests. The
composer (and, optionally, an LLM behind it) does the wording.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

LEAVE_BALANCE_RE = re.compile(
    r"\bhow many\b[^?]{0,30}\b(leave|casual|sick|earned|comp off)\b[^?]{0,20}\b(days?|left)?|"
    r"\b(leave|casual|sick|earned|comp off)\b[^?]{0,30}\b(left|remaining|balance|available|used)\b|"
    r"\b(leave balance|balance leave|how much leave)\b",
    re.I,
)
PROFILE_RE = re.compile(
    r"\b(who is my manager|my manager|my department|my designation|my profile|my details|my joining date|"
    r"when did i join|my employee id|my record|my pan|my phone|my email)\b",
    re.I,
)
ASSET_RE = re.compile(r"\b(my laptop|which laptop|my device|my assets|my monitor|my equipment|asset tag)\b", re.I)
TICKET_LIST_RE = re.compile(r"\b(my tickets|ticket status|status of (my )?ticket|open tickets|any update on)\b", re.I)
TICKET_ID_RE = re.compile(r"\bHD-?(\d{4})\b", re.I)
TICKET_CREATE_RE = re.compile(
    r"\b(raise|create|open|log|file|submit|register)\b[^.\n]{0,30}\bticket\b|"
    r"\b(report|log)\b[^.\n]{0,30}\b(broken|not working|issue|problem|fault)\b|"
    r"\b(need|want|request)\b[^.\n]{0,30}\b(access|a laptop|a monitor|software|licen[cs]e|vpn|permission)\b",
    re.I,
)
POLICY_HINT_RE = re.compile(
    r"\b(policy|policies|allowed|entitled|eligible|rule|rules|process|procedure|how do i|how can i|"
    r"what happens|is it ok|can i|am i allowed|notice|deadline|sla|limit|cap|reimburse|claim|carry forward|"
    r"encash|accrue|accrual|blackout)\b",
    re.I,
)

CATEGORY_HINTS = [
    ("Hardware", r"\b(laptop|monitor|keyboard|mouse|headset|dock|charger|screen|battery|fan)\b"),
    ("Software", r"\b(install|software|licen[cs]e|tool|application|app|ide|figma|docker)\b"),
    ("Access and accounts", r"\b(access|permission|account|password|login|mfa|badge|distribution list|alias)\b"),
    ("Network and VPN", r"\b(vpn|network|wifi|wi-fi|internet|connection|firewall)\b"),
    ("Email and collaboration", r"\b(email|mailbox|calendar|drive|sharepoint|slack)\b"),
    ("Security", r"\b(phishing|stolen|lost device|breach|security incident|malware|virus)\b"),
]

URGENT_RE = re.compile(r"\b(urgent|asap|immediately|blocked|critical|down|cannot work|can't work|not able to work)\b", re.I)


@dataclass
class Plan:
    route: str
    tool_calls: list[tuple[str, dict]] = field(default_factory=list)
    wants_policy: bool = False
    reasons: list[str] = field(default_factory=list)
    ticket: dict | None = None
    missing: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "route": self.route,
            "tool_calls": [{"tool": name, "arguments": args} for name, args in self.tool_calls],
            "wants_policy": self.wants_policy,
            "reasons": self.reasons,
        }


def _ticket_draft(question: str) -> dict:
    category = "Other"
    for name, pattern in CATEGORY_HINTS:
        if re.search(pattern, question, re.I):
            category = name
            break
    priority = "P2" if URGENT_RE.search(question) else "P3"
    summary = re.sub(r"\s+", " ", question).strip()
    summary = re.sub(r"^(please\s+)?(raise|create|open|log|file|submit|register)\s+(a\s+)?ticket\s*(for|about|that|:)?\s*", "", summary, flags=re.I)
    summary = summary[:300].strip() or question[:300]
    return {"category": category, "priority": priority, "summary": summary}


def make_plan(question: str, employee_id: str, target_id: str | None = None) -> Plan:
    """`employee_id` is who is signed in; `target_id` is whose record the question is about."""
    text = question or ""
    lookup_id = target_id or employee_id
    reasons: list[str] = []
    tool_calls: list[tuple[str, dict]] = []

    ticket_id = TICKET_ID_RE.search(text)
    if ticket_id:
        tool_calls.append(("get_ticket", {"ticket_id": f"HD-{ticket_id.group(1)}"}))
        reasons.append("ticket number in the question")

    wants_balance = bool(LEAVE_BALANCE_RE.search(text))
    wants_profile = bool(PROFILE_RE.search(text))
    wants_assets = bool(ASSET_RE.search(text))
    wants_tickets = bool(TICKET_LIST_RE.search(text))
    wants_ticket_create = bool(TICKET_CREATE_RE.search(text)) and not ticket_id
    wants_policy = bool(POLICY_HINT_RE.search(text))

    if wants_balance:
        tool_calls.append(("get_leave_balance", {"employee_id": lookup_id}))
        reasons.append("leave balance question")
    if wants_profile:
        tool_calls.append(("get_employee", {"employee_id": lookup_id}))
        reasons.append("employee profile question")
    if wants_assets:
        tool_calls.append(("get_assets", {"employee_id": lookup_id}))
        reasons.append("asset question")
    if wants_tickets and not ticket_id:
        tool_calls.append(("list_tickets", {"employee_id": lookup_id}))
        reasons.append("ticket list question")

    ticket = None
    if wants_ticket_create:
        # A ticket request is an action, not a lookup: keep the plan to the one call it needs.
        tool_calls = []
        ticket = _ticket_draft(text)
        if len(ticket["summary"]) < 8:
            return Plan("ticket_clarify", tool_calls, wants_policy, reasons + ["ticket request without detail"], ticket,
                        missing=["what the issue is"])
        tool_calls.append(("create_ticket", {"employee_id": lookup_id, **ticket}))
        reasons.append("ticket creation request")
        return Plan("ticket_create", tool_calls, wants_policy, reasons, ticket)

    if tool_calls and wants_policy:
        return Plan("mixed", tool_calls, True, reasons + ["policy question alongside employee data"])
    if tool_calls:
        return Plan("employee_data", tool_calls, False, reasons)
    if wants_policy:
        return Plan("policy", [], True, reasons + ["policy vocabulary"])
    return Plan("policy", [], True, reasons + ["default to policy search"])
