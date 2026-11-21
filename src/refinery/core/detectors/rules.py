"""Deterministic pattern detectors for structured identifiers."""

from __future__ import annotations

import re

from refinery.core.models import Entity

_NAME = "rules"

_EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)
_URL_TAIL = ".,;:!?"
_PHONE = re.compile(
    r"(?<![\w/])(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?!\d)"
)
_INTL_PHONE = re.compile(r"(?<![\w/])\+\d{1,3}(?:[\s.-]?\d{2,4}){2,4}(?!\d)")
_CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_SSN = re.compile(r"(?<![\d-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\d-])")
_IPV4 = re.compile(
    r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])"
)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
_ACCOUNT = re.compile(
    r"\b(?:account|acct|card|policy|member|customer|order)\s*(?:#|no\.?|number|id)\s*[:#]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9-]{3,})",
    re.IGNORECASE,
)


def luhn_ok(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    for i, n in enumerate(reversed(nums)):
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _iban_ok(raw: str) -> bool:
    s = raw.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    moved = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in moved)
    return int(num) % 97 == 1


def detect(text: str) -> list[Entity]:
    """Find rule-based entities. Results may overlap; use `chain.merge` to resolve."""
    out: list[Entity] = []

    def add(m_start: int, m_end: int, typ: str, score: float = 0.95) -> None:
        out.append(Entity(start=m_start, end=m_end, type=typ, score=score, detector=_NAME))

    for m in _EMAIL.finditer(text):
        add(m.start(), m.end(), "EMAIL")
    for m in _URL.finditer(text):
        end = m.end()
        while end > m.start() and text[end - 1] in _URL_TAIL:
            end -= 1
        add(m.start(), end, "URL", 0.9)
    for m in _SSN.finditer(text):
        add(m.start(), m.end(), "US_SSN")
    for m in _CARD.finditer(text):
        if luhn_ok(m.group()):
            add(m.start(), m.end(), "CREDIT_CARD")
    for m in _IPV4.finditer(text):
        add(m.start(), m.end(), "IP_ADDRESS")
    for m in _IBAN.finditer(text):
        if _iban_ok(m.group()):
            add(m.start(), m.end(), "IBAN")
    for rx in (_PHONE, _INTL_PHONE):
        for m in rx.finditer(text):
            digits = sum(c.isdigit() for c in m.group())
            if 10 <= digits <= 15:
                add(m.start(), m.end(), "PHONE", 0.85)
    for m in _ACCOUNT.finditer(text):
        val = m.group(1)
        if any(c.isdigit() for c in val):
            add(m.start(1), m.end(1), "ACCOUNT_NUMBER", 0.8)
    return sorted(out, key=lambda e: (e.start, e.end))
