"""Short excerpts for crowd workers, and a check that they hold no identifiers."""

from __future__ import annotations

import re
from collections.abc import Iterable

from refinery.core.detectors import rules, secrets


def make(text: str, max_chars: int = 400) -> str:
    """Trim to `max_chars`, cutting at a sentence end if possible, else a word boundary."""
    text = " ".join((text or "").split())
    if len(text) <= max_chars:
        return text
    window = text[:max_chars]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", window)]
    if ends and ends[-1] >= max_chars * 0.4:
        return window[: ends[-1]]
    cut = window.rsplit(" ", 1)[0] if " " in window else window
    return cut.rstrip(",;:") + "..."


def has_identifiers(text: str, extra_terms: Iterable[str] = ()) -> bool:
    if rules.detect(text) or secrets.detect(text):
        return True
    low = text.lower()
    return any(t and t.lower() in low for t in extra_terms)
