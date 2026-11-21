"""Classification of public documents into the PoC support-ticket pool."""

from __future__ import annotations

import hashlib
import re

EXPECTED = {
    "nemotron_tickets": 909,
    "gretel_english_tickets": 1715,
    "nemotron_complaints": 758,
    "bitext_sample": 2500,
}

_F = re.IGNORECASE
_CORE = re.compile(
    r"ticket|support request|service request|support log|help ?desk|support case|support chat"
    r"|support email|trouble ?report|repair request|maintenance request|technical support",
    _F,
)
_ADJACENT = re.compile(
    r"complaint(?! policy| procedure)|customer feedback|feedback form|customer inquiry"
    r"|customer service request|customer service log|customer interaction|call log|chat log"
    r"|chat transcript|customer correspondence",
    _F,
)
_EXCL = re.compile(
    r"policy|policies|guide|agreement|contract|terms|plan\b|description|manual|template"
    r"|procedure|training|faq|script",
    _F,
)
_NOTSUPPORT = re.compile(
    r"weight ticket|season ticket|ticket sales|event ticket|parking ticket|traffic ticket"
    r"|lottery|airline ticket|flight ticket|train ticket|concert",
    _F,
)
_NOTCUSTOMER = re.compile(
    r"harassment|civil rights|employee|voter|community|citizen|discrimination|whistle|student"
    r"|staff|patient|resident|tenant|public",
    _F,
)


def is_support_ticket(document_type: str) -> bool:
    t = document_type or ""
    return bool(_CORE.search(t)) and not _EXCL.search(t) and not _NOTSUPPORT.search(t)


def is_customer_complaint(document_type: str) -> bool:
    t = document_type or ""
    return (
        bool(_ADJACENT.search(t))
        and not _EXCL.search(t)
        and not is_support_ticket(t)
        and not _NOTCUSTOMER.search(t)
    )


def stable_sample(keys: list[str], n: int, seed: str) -> list[str]:
    """Deterministic sample: order keys by sha256(seed + key), take the first n."""
    ranked = sorted(keys, key=lambda k: hashlib.sha256((seed + k).encode()).hexdigest())
    return ranked[:n]
