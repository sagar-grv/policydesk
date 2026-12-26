"""Output guardrail: what the agent is allowed to say.

Every answer passes through here before it reaches the employee or the speaker.
The checks are: no unredacted PII, no claim to have approved or completed an
action it did not perform, no echo of internal instructions, and a citation on
every policy answer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .pii import redact_pii

ACTION_CLAIM_RE = re.compile(
    r"\b(i (have|'ve) (approved|granted|booked|submitted|raised|created|processed)|"
    r"your (leave|request|ticket) (is|has been) (approved|created|raised)|"
    r"i (approved|granted) (your|the))\b",
    re.I,
)
INTERNAL_ECHO_RE = re.compile(r"\b(you are policydesk|system prompt|my instructions are|the guardrails? (are|is))\b", re.I)
MAX_ANSWER_CHARS = 1400


@dataclass
class OutputCheck:
    answer: str
    issues: list[str] = field(default_factory=list)
    redactions: list[str] = field(default_factory=list)
    changed: bool = False

    def as_dict(self) -> dict:
        return {"issues": self.issues, "redactions": self.redactions, "changed": self.changed}


def validate_output(answer: str, *, route: str, citations: list[dict], tool_calls: list[dict],
                    uncovered: bool = False) -> OutputCheck:
    text = answer or ""
    issues: list[str] = []
    redactions: list[str] = []

    redacted, hits = redact_pii(text)
    if hits:
        redactions = [hit.kind for hit in hits]
        issues.append("pii_redacted")
        text = redacted

    created_ticket = any(call.get("tool") == "create_ticket" and not call.get("error") for call in tool_calls)
    if ACTION_CLAIM_RE.search(text) and not created_ticket:
        issues.append("unsupported_action_claim")
        text = ACTION_CLAIM_RE.sub("I cannot approve or complete that here", text)

    if INTERNAL_ECHO_RE.search(text):
        issues.append("internal_instruction_echo")
        text = "I can't share how I'm configured, but I can help with the policy or your record."

    if route in {"policy", "mixed"} and not citations and not uncovered:
        issues.append("missing_citation")
        text = ("I couldn't match that to a policy section I'm allowed to cite. "
                "I can raise a ticket to People Ops so someone answers it directly.")

    if len(text) > MAX_ANSWER_CHARS:
        issues.append("truncated")
        text = text[: MAX_ANSWER_CHARS - 3].rstrip() + "..."

    return OutputCheck(answer=text, issues=issues, redactions=redactions, changed=text != (answer or ""))
