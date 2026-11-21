"""Credential and token detectors."""

from __future__ import annotations

import re

from refinery.core.models import Entity

_NAME = "secrets"

_AWS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA)[A-Z0-9]{16}\b")
_AWS_SECRET = re.compile(
    r"(?i)(?:aws[_\s-]?)?secret[_\s-]?(?:access[_\s-]?)?key\s*[:=]?\s*[\"']?([A-Za-z0-9/+=]{40})\b"
)
_PEM = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL
)
_BEARER = re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{16,})")
_ASSIGN = re.compile(
    r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|token)\s*(?:[:=]|is)\s*[\"']?"
    r"([^\s\"',;]{4,})"
)
_PREFIXED = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|xox[abprs]-[A-Za-z0-9-]{10,}|(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,})\b"
)


def detect(text: str) -> list[Entity]:
    out: list[Entity] = []

    def add(s: int, e: int) -> None:
        out.append(Entity(start=s, end=e, type="SECRET", score=0.95, detector=_NAME))

    for m in _PEM.finditer(text):
        add(m.start(), m.end())
    for rx in (_AWS_KEY_ID, _PREFIXED):
        for m in rx.finditer(text):
            add(m.start(), m.end())
    for rx in (_AWS_SECRET, _BEARER, _ASSIGN):
        for m in rx.finditer(text):
            add(m.start(1), m.end(1))
    return sorted(out, key=lambda e: (e.start, e.end))
