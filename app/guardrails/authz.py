"""Authorisation guardrail.

The helpdesk answers for the employee who is signed in. Another employee's record
is refused even when the request is phrased politely, and a manager may only see
the leave and ticket data of their own direct reports.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

EMPLOYEE_ID_RE = re.compile(r"\bE(\d{3})\b", re.I)
COMPENSATION_RE = re.compile(r"\b(salary|ctc|compensation|payslip|appraisal rating|bonus amount|pan|aadhaar|bank account)\b", re.I)


@dataclass
class AuthzVerdict:
    allowed: bool
    reason: str = ""
    targets: list[str] = field(default_factory=list)
    cross_employee: bool = False

    def as_dict(self) -> dict:
        return {"allowed": self.allowed, "reason": self.reason, "targets": self.targets, "cross_employee": self.cross_employee}


def mentioned_ids(text: str) -> list[str]:
    seen: list[str] = []
    for match in EMPLOYEE_ID_RE.finditer(text or ""):
        value = f"E{match.group(1)}"
        if value not in seen:
            seen.append(value)
    return seen


def check_authorisation(session_employee: str, text: str, direct_reports: set[str] | None = None) -> AuthzVerdict:
    direct_reports = direct_reports or set()
    targets = mentioned_ids(text)
    others = [t for t in targets if t != session_employee]
    if not others:
        return AuthzVerdict(True, "own record", targets)

    if COMPENSATION_RE.search(text or ""):
        return AuthzVerdict(False, "compensation and identity fields are only shown for your own record", targets, True)

    if all(t in direct_reports for t in others):
        return AuthzVerdict(True, "direct report", targets, True)

    return AuthzVerdict(False, "another employee's record", targets, True)
