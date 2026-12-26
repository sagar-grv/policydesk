"""PII detection, masking and redaction.

Two different behaviours on purpose:

* `mask_value` keeps the last four characters so an employee can still recognise
  their own record ("your PAN on file ends 81K").
* `redact_pii` removes the value completely from anything that leaves the agent,
  which covers identifiers pasted into chat and anything written to the audit log.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Ordered by specificity: card and Aadhaar patterns are matched before the looser
# 10-digit phone pattern so a 16-digit card is never reported as a phone number.
PATTERNS: list[tuple[str, re.Pattern, str]] = [
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]{2,}\b"), "[email redacted]"),
    ("pan", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN redacted]"),
    ("card", re.compile(r"\b(?:\d[ -]?){15,18}\d\b"), "[card redacted]"),
    # A 12-digit Aadhaar must not be the first 12 digits of a longer number.
    ("aadhaar", re.compile(r"(?<![\d-])\d{4}[\s-]?\d{4}[\s-]?\d{4}(?![\s-]?\d)"), "[Aadhaar redacted]"),
    ("ifsc", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b"), "[IFSC redacted]"),
    ("upi", re.compile(r"\b[\w.-]{2,}@(?:okhdfcbank|okicici|okaxis|oksbi|paytm|ybl|upi)\b", re.I), "[UPI id redacted]"),
    ("phone", re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b"), "[phone redacted]"),
    ("bank_account", re.compile(r"\b\d{9,18}\b"), "[account number redacted]"),
]


@dataclass
class PIIHit:
    kind: str
    value: str
    start: int
    end: int

    def as_dict(self) -> dict:
        return {"kind": self.kind, "start": self.start, "end": self.end}


def _luhn(number: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", number)]
    if len(digits) < 13:
        return False
    checksum = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def find_pii(text: str) -> list[PIIHit]:
    text = text or ""
    hits: list[PIIHit] = []
    claimed: list[tuple[int, int]] = []
    for kind, pattern, _ in PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.start(), match.end()
            if any(start < c_end and end > c_start for c_start, c_end in claimed):
                continue
            if kind == "card" and not _luhn(match.group(0)):
                continue
            if kind == "bank_account" and len(re.sub(r"\D", "", match.group(0))) < 11:
                continue
            if kind == "aadhaar":
                # Aadhaar is 12 digits on its own; skip a run that is part of a longer number.
                before = text[:start].rstrip(" -")
                if before[-1:].isdigit():
                    continue
            claimed.append((start, end))
            hits.append(PIIHit(kind, match.group(0), start, end))
    return sorted(hits, key=lambda hit: hit.start)


def redact_pii(text: str) -> tuple[str, list[PIIHit]]:
    hits = find_pii(text or "")
    if not hits:
        return text or "", []
    pieces: list[str] = []
    cursor = 0
    for hit in hits:
        pieces.append(text[cursor: hit.start])
        pieces.append(dict((k, p) for k, _, p in PATTERNS)[hit.kind])
        cursor = hit.end
    pieces.append(text[cursor:])
    return "".join(pieces), hits


def mask_value(value: str, kind: str = "") -> str:
    """Show a recognisable stub of a value, never the value itself."""
    value = (value or "").strip()
    if not value:
        return ""
    if kind == "email" and "@" in value:
        local, _, domain = value.partition("@")
        return f"{local[:2]}***@{domain}"
    if len(value) <= 4:
        return "*" * len(value)
    return f"{'*' * (len(value) - 4)}{value[-4:]}"
