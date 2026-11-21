"""Grant checks: may this supplier's data be used for this purpose today?"""

from __future__ import annotations

from datetime import date

from refinery.core.models import Grant


def allows(grant: Grant | None, use: str, today: date) -> tuple[bool, str]:
    """Return (allowed, reason). Reason is `ok` or why the use is refused."""
    if grant is None:
        return False, "no-grant"
    if grant.revoked:
        return False, "revoked"
    if today < grant.starts:
        return False, "not-started"
    if grant.ends is not None and today > grant.ends:
        return False, "expired"
    if use not in grant.uses:
        return False, "use-not-granted"
    return True, "ok"


def tier_allowed(grant: Grant, tier: str) -> bool:
    """Whether the grant lets records be sent to this labeling tier."""
    return tier in grant.labeling_tiers
