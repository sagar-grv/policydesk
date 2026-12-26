"""Query expansion for the lexical half of retrieval.

Policy documents use one wording and employees use another: someone asks about an
"SLA", the handbook says "service levels". Embeddings handle some of that; a small
explicit synonym table handles the rest and is easy to test and to extend.
"""
from __future__ import annotations

SYNONYMS: dict[str, list[str]] = {
    "sla": ["service level", "response", "resolution", "priority"],
    "respond": ["response", "resolution"],
    "response": ["respond", "resolution"],
    "outage": ["down", "production", "critical"],
    "down": ["outage"],
    "wfh": ["remote", "work from home", "hybrid"],
    "remote": ["work from home", "hybrid"],
    "vacation": ["leave", "holiday"],
    "time off": ["leave"],
    "laptop": ["device", "hardware", "asset"],
    "device": ["laptop", "hardware"],
    "reimburse": ["expense", "claim"],
    "reimbursement": ["expense", "claim"],
    "claim": ["expense", "reimburse"],
    "notice": ["resignation", "resign"],
    "resign": ["notice", "resignation"],
    "password": ["credentials", "mfa", "reset"],
    "vpn": ["remote access", "network"],
    "probation": ["confirmation"],
    "ticket": ["helpdesk", "request", "issue"],
    "helpdesk": ["ticket", "service desk"],
    "install": ["software", "licence", "license"],
    "software": ["install", "licence", "license"],
    "insurance": ["medical", "health"],
    "holiday": ["leave", "public holiday"],
    "in a row": ["consecutive", "consecutively"],
    "back to back": ["consecutive"],
    "consecutive": ["in a row"],
    "sick note": ["medical certificate"],
    "medical certificate": ["sick leave"],
}


def expand_query(text: str) -> str:
    lowered = (text or "").lower()
    additions: list[str] = []
    for term, expansions in SYNONYMS.items():
        if term in lowered:
            additions.extend(expansions)
    if not additions:
        return text
    return f"{text} {' '.join(dict.fromkeys(additions))}"
