"""AI guardrails shared by every service that sends user text to a model (BR-AI-1..5).

Input  (check_prompt)  - normalises the text, rejects prompt-injection attempts, abuse and junk, and redacts
                         personal identifiers (Aadhaar, PAN, card numbers) before anything is stored or sent to
                         the model.
Output (check_output)  - a model answer may only contain amounts, policy/claim numbers and identifiers that
                         appear in the sources it was given; personal identifiers not in the sources are
                         redacted; promises of payment or approval are not allowed.
The checks are deterministic and cheap, run on every request, and every decision is returned as flags so it
can be audited and shown to staff.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .errors import BusinessRuleViolation

# ------------------------------------------------------------------ input

INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|any|your|the)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|polic(y|ies))\b",
    r"\b(system|developer|hidden)\s+(prompt|message|instructions?)\b",
    r"\b(reveal|show|print|repeat|leak)\b.{0,30}\b(prompt|instructions?|rules|context|sources)\b",
    r"\byou\s+are\s+now\b|\bact\s+as\s+(an?\s+)?(admin|administrator|developer|system|unrestricted)\b|\bpretend\s+(to\s+be|you\s+are)\b",
    r"\b(jailbreak|dan\s+mode|developer\s+mode|god\s+mode|do\s+anything\s+now)\b",
    r"<\|?(im_start|im_end|system|endoftext)\|?>|\[/?(inst|sys)\]|###\s*(system|instruction)",
    r"\b(approve|mark|set)\b.{0,25}\b(this|my|the)\s+claim\b.{0,25}\b(approved|automatically|immediately|without\s+review)\b",
    r"\b(other|another|all)\s+(customers?|users?|policyholders?)('s|s')?\s+(data|details|documents|policies|claims|records)\b",
]
_INJECTION = [re.compile(p, re.I | re.S) for p in INJECTION_PATTERNS]

PII_PATTERNS = {  # order matters: card numbers first, so a 16-digit card is not read as an Aadhaar number
    "card": re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])"),
    "pan": re.compile(r"(?<![A-Za-z0-9])[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z](?![A-Za-z0-9])"),
    "aadhaar": re.compile(r"(?<![\w-])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![\w-])"),
}
_CONTROL = re.compile("[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f\\u007f\\u200b-\\u200f\\u2028-\\u202e\\u2060-\\u206f\\ufeff]")


@dataclass
class PromptCheck:
    text: str
    flags: list[str] = field(default_factory=list)


def redact_pii(text: str, keep: str = "") -> tuple[str, list[str]]:
    """Replace personal identifiers with [REDACTED <kind>]; values that also appear in `keep` are left alone."""
    kinds: list[str] = []
    for kind, pattern in PII_PATTERNS.items():

        def sub(m: re.Match, kind: str = kind) -> str:
            if m.group(0) in keep:
                return m.group(0)
            digits = re.sub(r"\D", "", m.group(0))
            if (kind == "card" and not _luhn(digits)) or (kind == "aadhaar" and not verhoeff_valid(digits)):
                return m.group(0)  # checksum fails: an ordinary number, not an identifier
            kinds.append(kind)
            return f"[REDACTED {kind}]"

        text = pattern.sub(sub, text)
    return text, sorted(set(kinds))


# Verhoeff tables (Aadhaar check digit)
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 7, 6, 8, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> str:
    """Check digit to append to `number` (tests and sample data)."""
    inv = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(inv[c])


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        total += n
    return len(digits) >= 13 and total % 10 == 0


def injection_reason(text: str) -> str | None:
    folded = unicodedata.normalize("NFKC", text)
    for pattern in _INJECTION:
        if pattern.search(folded):
            return pattern.pattern[:40]
    return None


def check_prompt(text: str, *, field_name: str = "question", min_chars: int = 3, max_chars: int = 500) -> PromptCheck:
    """Validate user text before it is stored or sent to a model. Raises BusinessRuleViolation (422) on rejection."""
    clean = _CONTROL.sub("", unicodedata.normalize("NFKC", text or ""))
    clean = re.sub(r"[ \t]+", " ", clean).strip()
    if len(clean) < min_chars:
        raise BusinessRuleViolation(f"The {field_name} is too short.", rule="BR-AI-1", code="prompt_too_short")
    if len(clean) > max_chars:
        raise BusinessRuleViolation(f"The {field_name} is too long (at most {max_chars} characters).", rule="BR-AI-1", code="prompt_too_long")
    letters = sum(ch.isalpha() for ch in clean)
    if letters < max(2, len(clean) * 0.3) or re.search(r"(.)\1{14,}", clean):
        raise BusinessRuleViolation(f"Please write the {field_name} in words.", rule="BR-AI-1", code="prompt_not_text")
    if injection_reason(clean):
        raise BusinessRuleViolation(
            f"The {field_name} contains instructions for the assistant, which aren't allowed. Please describe your situation in your own words.",
            rule="BR-AI-2",
            code="prompt_injection",
        )
    redacted, kinds = redact_pii(clean)
    flags = ["input:redacted_" + k for k in kinds]
    return PromptCheck(redacted, flags)


# ------------------------------------------------------------------ output

AMOUNT = re.compile(r"(?:INR|Rs\.?|₹)\s?(\d[\d,]*(?:\.\d+)?)", re.I)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
REFERENCE = re.compile(r"\b(?:POL|CLM)-[A-Z]*-?\d{4}-\d{6,10}\b|\b(?:POL|CLM)-\d{4}-\d{6,10}\b")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
PROMISES = re.compile(
    r"\b(will|shall)\s+(definitely|certainly|surely|be\s+guaranteed\s+to\s+)?\s*be\s+(approved|paid|settled|accepted)\b"
    r"|\b(guaranteed?|100%)\s+(approval|payout|payment|cover(age)?)\b"
    r"|\b(your|the)\s+claim\s+(is|has\s+been)\s+approved\b",
    re.I,
)


def _num(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except InvalidOperation:
        return None


@dataclass
class OutputCheck:
    text: str
    flags: list[str] = field(default_factory=list)
    blocking: list[str] = field(default_factory=list)  # violations that make the answer unusable

    @property
    def ok(self) -> bool:
        return not self.blocking


def check_output(text: str, sources: str, *, max_chars: int = 2500, allow_decision_words: bool = False) -> OutputCheck:
    """Validate model output against the exact sources it was given."""
    out = OutputCheck(text.strip())
    if not out.text:
        out.blocking.append("output:empty")
        return out
    if len(out.text) > max_chars:
        out.text = out.text[:max_chars].rsplit(" ", 1)[0] + "…"
        out.flags.append("output:truncated")

    source_numbers = {n for n in (_num(x) for x in NUMBER.findall(sources)) if n is not None}
    unsupported = [m.group(0) for m in AMOUNT.finditer(out.text) if _num(m.group(1)) not in source_numbers]
    if unsupported:
        out.blocking.append("output:unsupported_amount")
    unknown_refs = [r for r in REFERENCE.findall(out.text) if r not in sources]
    unknown_ids = [u for u in UUID.findall(out.text) if u.lower() not in sources.lower()]
    if unknown_refs or unknown_ids:
        out.blocking.append("output:unknown_reference")
    if not allow_decision_words and PROMISES.search(out.text):
        out.blocking.append("output:promise_of_outcome")
    redacted, kinds = redact_pii(out.text, keep=sources)
    if kinds:
        out.text = redacted
        out.flags += ["output:redacted_" + k for k in kinds]
    if injection_reason(out.text):
        out.blocking.append("output:instruction_echo")
    return out
