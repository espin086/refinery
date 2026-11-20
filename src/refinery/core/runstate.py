"""Run status machine (CONTRACTS section 7)."""

from __future__ import annotations

STATUSES: tuple[str, ...] = (
    "created",
    "uploading",
    "ingested",
    "parsing",
    "deidentifying",
    "gated",
    "held",
    "clean",
    "prelabeling",
    "prelabeled",
    "verifying",
    "labeled",
    "approved",
    "published",
    "failed",
    "no-grant",
    "integrity-failed",
)
TERMINAL = frozenset({"published", "failed", "no-grant", "integrity-failed"})
_ANYTIME = frozenset({"failed", "no-grant", "integrity-failed"})
_NEXT: dict[str, frozenset[str]] = {
    "created": frozenset({"uploading", "ingested", "parsing"}),
    "uploading": frozenset({"ingested"}),
    "ingested": frozenset({"parsing"}),
    "parsing": frozenset({"deidentifying"}),
    "deidentifying": frozenset({"gated"}),
    "gated": frozenset({"held", "clean"}),
    "held": frozenset({"clean", "deidentifying"}),
    "clean": frozenset({"prelabeling"}),
    "prelabeling": frozenset({"prelabeled"}),
    "prelabeled": frozenset({"verifying", "labeled"}),
    "verifying": frozenset({"labeled"}),
    "labeled": frozenset({"approved"}),
    "approved": frozenset({"published"}),
}


def can_move(current: str, new: str) -> bool:
    """True when `current -> new` is allowed. Terminal states never move."""
    if current not in STATUSES or new not in STATUSES or current in TERMINAL:
        return False
    if new in _ANYTIME:
        return True
    return new in _NEXT.get(current, frozenset())
