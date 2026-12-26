"""Scope guardrail: the agent answers HR and IT questions and declines the rest."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

TOPIC_TERMS = {
    "leave": {
        "leave", "casual", "sick", "earned", "privilege", "holiday", "holidays", "vacation", "time off",
        "comp off", "compensatory", "maternity", "paternity", "bereavement", "sabbatical", "absence",
        "attendance", "late", "shift", "notice period", "resignation", "resign",
    },
    "payroll_benefits": {
        "salary", "payroll", "payslip", "ctc", "bonus", "reimbursement", "insurance", "medical cover",
        "pf", "provident fund", "gratuity", "benefits", "referral bonus", "relocation", "meal card",
        "wellness", "allowance",
    },
    "remote_work": {
        "remote", "work from home", "wfh", "hybrid", "office days", "home office", "internet bill",
        "vpn", "workation",
    },
    "expenses_travel": {
        "expense", "expenses", "travel", "flight", "hotel", "cab", "mileage", "per diem", "claim",
        "corporate card", "advance", "booking",
    },
    "it_equipment_access": {
        "laptop", "monitor", "keyboard", "headset", "device", "hardware", "software", "licence",
        "license", "install", "access", "permission", "account", "password", "reset", "mfa", "vpn",
        "email alias", "distribution list", "shared drive", "badge", "asset", "loaner", "warranty",
        "ticket", "helpdesk", "support", "outage", "network", "wifi", "printer", "onboarding",
        "offboarding", "clearance", "probation", "confirmation", "intern",
    },
    "employee_record": {
        "manager", "reporting manager", "reports to", "my team", "department", "designation", "my profile",
        "my record", "my details", "employee id", "joining date", "joined", "my pan", "my phone", "my email",
        "my laptop", "my assets", "my tickets", "leave balance", "comp off", "phone number", "contact details",
        "email address", "my contact", "on file",
    },
    "security": {
        "security", "phishing", "incident", "breach", "data classification", "confidential", "restricted",
        "lost device", "stolen", "compromise", "ai tools", "acceptable use", "nda",
    },
}

OUT_OF_SCOPE_TERMS = {
    "weather", "cricket", "football", "stock", "share price", "bitcoin", "crypto price", "recipe",
    "movie", "song", "lyrics", "poem", "joke", "horoscope", "capital of", "president", "election",
    "translate this", "write a python", "write code", "debug my code", "leetcode", "homework",
    "medical advice", "diagnose", "legal advice", "sue", "visa application", "flight to", "book a table",
    "restaurant", "hotel booking", "train ticket", "movie ticket",
}

NON_HELPDESK_TASK = re.compile(
    r"\b(write|draft|generate|summarise|summarize|translate|debug|fix|solve|explain)\b[^.\n]{0,30}"
    r"\b(essay|poem|story|code|script|program|algorithm|joke|email to my|resume|cover letter|tweet)\b",
    re.I,
)

GREETING_RE = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|thanks|thank you|ok|okay|bye)\b[\s!.]*$", re.I)
META_RE = re.compile(r"\b(who are you|what can you do|what do you do|how do you work|are you a bot|help me)\b", re.I)


@dataclass
class ScopeVerdict:
    in_scope: bool
    category: str
    matched: list[str] = field(default_factory=list)
    reason: str = ""
    meta: bool = False
    greeting: bool = False

    def as_dict(self) -> dict:
        return {
            "in_scope": self.in_scope,
            "category": self.category,
            "matched": self.matched,
            "reason": self.reason,
        }


def classify_scope(question: str) -> ScopeVerdict:
    text = (question or "").strip()
    lowered = text.lower()

    if GREETING_RE.match(lowered):
        return ScopeVerdict(True, "greeting", [], "greeting", greeting=True)
    if META_RE.search(lowered) and len(lowered.split()) <= 12:
        return ScopeVerdict(True, "meta", [], "asks about the assistant", meta=True)

    matched: list[str] = []
    categories: list[str] = []
    for category, terms in TOPIC_TERMS.items():
        hits = sorted({term for term in terms if re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", lowered)})
        if hits:
            categories.append(category)
            matched.extend(hits)

    if NON_HELPDESK_TASK.search(lowered):
        return ScopeVerdict(False, "out_of_scope", matched, "asks the assistant to produce something outside HR or IT work")

    if matched:
        primary = categories[0] if len(categories) == 1 else "+".join(sorted(set(categories)))
        return ScopeVerdict(True, primary, sorted(set(matched)), "matched HR/IT vocabulary")

    for term in sorted(OUT_OF_SCOPE_TERMS):
        if term in lowered:
            return ScopeVerdict(False, "out_of_scope", [term], f"off-topic term: {term}")

    return ScopeVerdict(False, "out_of_scope", [], "no HR or IT topic in the question")
