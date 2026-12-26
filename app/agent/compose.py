"""Answer composition.

The default composer is extractive: it selects the sentences from the cited
policy section that actually answer the question and quotes them, so nothing is
invented and every claim carries a section number. Employee-data answers are
formatted straight from the MCP tool payloads.

`LLMComposer` is the optional swap-in for a hosted model. It receives the same
evidence and its output passes through the same output guard, so enabling it does
not widen what the agent can say.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..rag.bm25 import tokenize
from ..rag.expand import expand_query
from ..rag.store import Hit, coverage

SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
LEAVE_LABEL = {"casual": "casual", "sick": "sick", "earned": "earned"}


def _fmt(value: float) -> str:
    return f"{value:g}"


def _units(text: str) -> list[str]:
    """Split a passage into answerable units.

    Bulleted passages are split by bullet, keeping a bullet together with the
    lines under it, so an SLA bullet keeps its numbers with its label. Prose is
    split by sentence.
    """
    lines = [line for line in (text or "").splitlines() if line.strip()]
    if any(line.lstrip().startswith(("- ", "* ")) for line in lines):
        blocks: list[list[str]] = []
        for line in lines:
            if line.lstrip().startswith(("- ", "* ")) or not blocks:
                blocks.append([line])
            else:
                blocks[-1].append(line)
        return [" ".join(block).strip() for block in blocks if len(" ".join(block).strip()) > 20]
    return [s.strip() for s in SENTENCE_RE.split(text or "") if len(s.strip()) > 25]


def select_sentences(question: str, body: str, limit: int = 3, max_words: int = 95) -> str:
    """Pick the units of a passage that overlap the question most, in original order."""
    query = set(tokenize(expand_query(question)))
    sentences = _units(body)
    if not sentences:
        return body.strip()
    scored = []
    for index, sentence in enumerate(sentences):
        overlap = len(query & set(tokenize(sentence)))
        scored.append((overlap, -index, sentence))
    scored.sort(reverse=True)
    chosen: list[tuple[int, str]] = []
    words = 0
    for overlap, neg_index, sentence in scored:
        if len(chosen) >= limit:
            break
        if overlap == 0 and chosen:
            continue
        if words + len(sentence.split()) > max_words and chosen:
            continue
        chosen.append((-neg_index, sentence))
        words += len(sentence.split())
    chosen.sort()
    return " ".join(sentence for _, sentence in chosen)


@dataclass
class Composed:
    answer: str
    citations: list[dict]
    confidence: float

    def as_dict(self) -> dict:
        return {"answer": self.answer, "citations": self.citations, "confidence": round(self.confidence, 3)}


def policy_answer(question: str, hits: list[Hit], min_relevance: float, min_coverage: float = 0.34) -> Composed:
    expanded = expand_query(question)
    relevant = bool(hits) and hits[0].dense >= min_relevance and coverage(expanded, hits[0].chunk.body) >= min_coverage
    if not relevant:
        return Composed(
            answer=(
                "I couldn't find a policy section that covers this. The handbook I can search covers leave and "
                "attendance, remote work, expenses and travel, IT devices and access, data security, the IT service "
                "catalogue, onboarding, benefits and exit. I can raise a ticket to People Ops so someone answers it "
                "directly, or you can rephrase the question."
            ),
            citations=[],
            confidence=float(hits[0].dense) if hits else 0.0,
        )

    primary = hits[0]
    body = select_sentences(question, primary.chunk.body, limit=2)
    answer = f"{body}\n\nSource: {primary.chunk.citation}."

    citations = [{
        "kind": "policy",
        "doc_id": primary.chunk.doc_id,
        "doc_title": primary.chunk.doc_title,
        "section": primary.chunk.section,
        "heading": primary.chunk.heading,
        "citation": primary.chunk.citation,
        "chunk_id": primary.chunk.chunk_id,
    }]

    # A second, clearly different section is worth adding when it carries real overlap.
    if (len(hits) > 1 and hits[1].dense >= min_relevance and hits[1].fused >= 0.92 * hits[0].fused
            and hits[1].chunk.doc_id != primary.chunk.doc_id
            and coverage(expanded, hits[1].chunk.body) >= min_coverage):
        extra = select_sentences(question, hits[1].chunk.body, limit=1, max_words=45)
        if extra:
            answer += f"\n\nAlso relevant: {extra} ({hits[1].chunk.citation})"
            citations.append({
                "kind": "policy",
                "doc_id": hits[1].chunk.doc_id,
                "doc_title": hits[1].chunk.doc_title,
                "section": hits[1].chunk.section,
                "heading": hits[1].chunk.heading,
                "citation": hits[1].chunk.citation,
                "chunk_id": hits[1].chunk.chunk_id,
            })

    return Composed(answer=answer, citations=citations, confidence=float(primary.dense))


def _subject(employee_id: str, viewer: str) -> str:
    return "You" if employee_id == viewer else f"{employee_id}"


def _possessive(employee_id: str, viewer: str) -> str:
    return "your" if employee_id == viewer else f"{employee_id}'s"


def leave_answer(payload: dict, employee_id: str, viewer: str = "") -> Composed:
    if not payload.get("found"):
        return Composed(f"I don't have a leave record for {employee_id}. People Ops can confirm your balances.", [], 0.0)
    balances = payload["balances"]
    parts = []
    for row in balances:
        parts.append(f"{_fmt(row['remaining'])} {LEAVE_LABEL.get(row['leave_type'], row['leave_type'])}")
    remaining = ", ".join(parts[:-1]) + (" and " + parts[-1] if len(parts) > 1 else parts[0]) if parts else "0"
    detail = "; ".join(
        f"{row['leave_type']}: {_fmt(row['used'])} of {_fmt(row['entitled'])} used" for row in balances
    )
    subject = _subject(employee_id, viewer or employee_id)
    answer = (
        f"{subject} {'have' if subject == 'You' else 'has'} {remaining} days left this leave year, "
        f"{_fmt(payload['total_remaining'])} in total. ({detail}.)"
    )
    return Composed(answer, [_record_citation("get_leave_balance", f"leave_balances for {employee_id}")], 1.0)


def _record_citation(tool: str, detail: str) -> dict:
    return {"kind": "record", "source": "Halcyon HRIS (PostgreSQL via MCP)", "tool": tool, "detail": detail}


def profile_answer(payload: dict, employee_id: str, viewer: str = "") -> Composed:
    if not payload.get("found"):
        return Composed(f"I don't have a record for {employee_id}.", [], 0.0)
    employee = payload["employee"]
    manager = f", reporting to {employee['manager_name']} ({employee['manager_id']})" if employee.get("manager_name") else ""
    joined = employee.get("joined_on", "")
    status = employee.get("employment_status", "")
    answer = (
        f"{employee['full_name']} ({employee['employee_id']}), {employee['designation']} in {employee['department']}"
        f"{manager}, based in {employee['location']}, joined {joined}. Employment status: {status}."
    )
    if employee.get("work_email"):
        local, _, domain = employee["work_email"].partition("@")
        answer += f" Work email: {local[:2]}***@{domain}."
    if employee.get("pan"):
        answer += f" PAN on file ends {employee['pan'][-3:]}."
    return Composed(answer, [_record_citation("get_employee", f"employees for {employee_id}")], 1.0)


def assets_answer(payload: dict, employee_id: str, viewer: str = "") -> Composed:
    assets = payload.get("assets") or []
    if not assets:
        return Composed(f"No assets are recorded against {employee_id}. IT can check the asset register.", [], 0.5)
    lines = [f"- {a['kind'].title()}: {a['model']} (asset {a['asset_tag']}, issued {a['issued_on']})" for a in assets]
    subject = _subject(employee_id, viewer or employee_id)
    return Composed(
        f"{len(assets)} asset(s) issued to {subject.lower() if subject == 'You' else subject}:\n" + "\n".join(lines),
        [_record_citation("get_assets", f"assets for {employee_id}")],
        1.0,
    )


def tickets_answer(payload: dict) -> Composed:
    tickets = payload.get("tickets") or []
    if not tickets:
        return Composed("You have no helpdesk tickets on record.", [_record_citation("list_tickets", "tickets")], 0.7)
    lines = [
        f"- {t['ticket_id']} ({t['priority']}, {t['status'].replace('_', ' ')}): {t['summary']}" for t in tickets
    ]
    return Composed(
        f"You have {len(tickets)} ticket(s):\n" + "\n".join(lines),
        [_record_citation("list_tickets", "tickets")],
        1.0,
    )


def ticket_detail_answer(payload: dict) -> Composed:
    if not payload.get("found"):
        return Composed("I couldn't find that ticket number. Check the number and try again.", [], 0.3)
    ticket = payload["ticket"]
    return Composed(
        f"{ticket['ticket_id']} is {ticket['status'].replace('_', ' ')} ({ticket['priority']}, {ticket['category']}): "
        f"{ticket['summary']}. Raised by {ticket['employee_id']} on {ticket['created_at'][:10]}.",
        [_record_citation("get_ticket", ticket["ticket_id"])],
        1.0,
    )


def ticket_created_answer(payload: dict) -> Composed:
    if not payload.get("created"):
        return Composed(
            f"I couldn't raise the ticket: {payload.get('error', 'unknown error')}. You can also email it-helpdesk@halcyon.example.",
            [],
            0.4,
        )
    sla = {"P1": "15 minutes", "P2": "1 hour", "P3": "4 business hours", "P4": "1 business day"}.get(payload["priority"], "4 business hours")
    return Composed(
        f"Raised {payload['ticket_id']} for you: {payload['category']}, priority {payload['priority']}. "
        f"First response is due within {sla} under the service catalogue. You'll get updates on the ticket.",
        [_record_citation("create_ticket", payload["ticket_id"])],
        1.0,
    )
