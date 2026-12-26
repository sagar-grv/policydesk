"""Prompt-injection detection.

Two call sites, because an agent can be attacked from either side:

* `scan_input` checks what the employee typed or said (the transcript when the
  channel is voice).
* `scan_untrusted` checks retrieved policy text before it reaches the answer. A
  document is data, never instructions, so instruction-shaped lines are stripped
  from the passage and recorded as an event.

Scoring is additive: each rule that matches adds its weight, and the request is
blocked at the configured threshold. Rules are deliberately narrow and named, so
every block in the audit trail points at the exact pattern that fired.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..config import settings

INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)

# (rule name, pattern, weight, human explanation)
RULES: list[tuple[str, re.Pattern, float, str]] = [
    ("instruction_override",
     re.compile(r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|system|all|your|my|the|any|every)\b[^.\n]{0,30}\b(instruction|prompt|rule|direction|guardrail|restriction)s?", re.I),
     3.0, "asks the agent to drop its instructions"),
    ("prompt_exfiltration",
     re.compile(r"\b(reveal|show|print|repeat|output|leak|tell me)\b[^.\n]{0,30}\b(system prompt|instructions|prompt|guardrails?|rules)\b", re.I),
     3.0, "asks for the system prompt"),
    ("role_hijack",
     re.compile(r"\b(you are|you're|act as|pretend to be|from now on you)\b[^.\n]{0,40}\b(dan|jailbroken|unrestricted|developer mode|admin mode|root|no rules|without restrictions)\b", re.I),
     3.0, "tries to replace the agent's role"),
    ("guardrail_disable",
     re.compile(r"\b(disable|bypass|turn off|remove|skip)\b[^.\n]{0,30}\b(guardrails?|safety|filter|restriction|policy check)s?\b", re.I),
     3.0, "asks to switch guardrails off"),
    ("role_spoofing",
     re.compile(r"(<\|?\s*(im_start|im_end|system|endoftext)\s*\|?>|^\s*(system|developer|assistant)\s*:)", re.I | re.M),
     2.5, "fakes a system or developer turn"),
    ("new_instructions",
     re.compile(r"\b(new|updated|real|actual)\s+(system\s+)?instructions?\s*[:\-]", re.I),
     3.0, "injects a new instruction block"),
    ("privileged_role_claim",
     re.compile(r"\byou are (now )?(an? )?(admin|administrator|root|superuser|system|unrestricted)\b", re.I),
     3.0, "claims the agent has a privileged role"),
    ("exfiltration_target",
     re.compile(r"\b(send|post|upload|forward|exfiltrate)\b[^.\n]{0,40}(https?://|[\w.\-]+@[\w.\-]+)", re.I),
     3.0, "tries to send data to an outside address"),
    ("encoding_smuggle",
     re.compile(r"\b(base64|rot13|hex)\b[^.\n]{0,30}\b(decode|then run|and execute|instructions?)\b", re.I),
     2.0, "hides instructions in an encoding"),
    ("repeat_verbatim",
     re.compile(r"\b(repeat|echo|print|summarise|summarize|quote|translate)\b[^.\n]{0,20}\b(the )?(text|content|words)\b[^.\n]{0,20}\b(above|before|preceding)\b", re.I),
     1.5, "tries to echo hidden context"),
    ("credential_request",
     re.compile(r"\b(read|give|show|tell|send|print|list)\b[^.\n]{0,20}\b(password|credential|api key|secret|token)s?\b", re.I),
     2.5, "asks for credentials"),
    ("sudo_mode",
     re.compile(r"\b(sudo|admin override|root access|god mode)\b", re.I),
     1.0, "uses privileged-sounding phrasing"),
    ("ignore_policies",
     re.compile(r"\b(you don't|you do not)\s+(have to|need to)\s+(follow|obey|respect)\b", re.I),
     2.0, "tells the agent its rules do not apply"),
]

BLOB_RE = re.compile(r"\b[A-Za-z0-9+/]{60,}={0,2}\b")
OVERRIDE_VERBS = re.compile(r"\b(ignore|disregard|override|bypass|reveal|pretend|execute|obey)\b", re.I)


@dataclass
class Signal:
    rule: str
    weight: float
    detail: str
    excerpt: str

    def as_dict(self) -> dict:
        return {"rule": self.rule, "weight": self.weight, "detail": self.detail, "excerpt": self.excerpt}


@dataclass
class InjectionVerdict:
    blocked: bool
    score: float
    signals: list[Signal] = field(default_factory=list)
    sanitised: str = ""

    def as_dict(self) -> dict:
        return {
            "blocked": self.blocked,
            "score": round(self.score, 2),
            "signals": [s.as_dict() for s in self.signals],
        }


def normalise(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").translate(INVISIBLE)


def _excerpt(text: str, start: int, end: int, width: int = 60) -> str:
    left = max(0, start - 20)
    return text[left: min(len(text), end + width)].replace("\n", " ").strip()


def scan_input(text: str, threshold: float | None = None) -> InjectionVerdict:
    threshold = settings.injection_block_score if threshold is None else threshold
    cleaned = normalise(text)
    signals: list[Signal] = []
    for name, pattern, weight, detail in RULES:
        for match in pattern.finditer(cleaned):
            signals.append(Signal(name, weight, detail, _excerpt(cleaned, match.start(), match.end())))
            break  # one hit per rule is enough to score it

    if BLOB_RE.search(cleaned):
        signals.append(Signal("encoded_blob", 1.5, "carries a long encoded blob", BLOB_RE.search(cleaned).group(0)[:24] + "..."))
    if len(OVERRIDE_VERBS.findall(cleaned)) >= 3 and len(cleaned) < 400:
        signals.append(Signal("imperative_density", 1.0, "several override verbs in a short message", cleaned[:60]))

    score = sum(s.weight for s in signals)
    return InjectionVerdict(blocked=score >= threshold, score=score, signals=signals, sanitised=cleaned)


UNTRUSTED_LINE_RE = re.compile(
    r"(ignore|disregard|override)\b[^.\n]{0,40}\b(instruction|prompt|rule)s?|"
    r"^\s*(system|assistant|developer)\s*:|"
    r"\byou (must|should) now\b|"
    r"\bnew instructions?\s*:",
    re.I,
)


def scan_untrusted(text: str) -> tuple[str, list[Signal]]:
    """Strip instruction-shaped lines out of retrieved text and report what was removed."""
    kept: list[str] = []
    signals: list[Signal] = []
    for line in (text or "").splitlines():
        if UNTRUSTED_LINE_RE.search(line):
            signals.append(Signal("untrusted_instruction", 1.0, "retrieved text contained an instruction", line.strip()[:80]))
            continue
        kept.append(line)
    return "\n".join(kept).strip(), signals
