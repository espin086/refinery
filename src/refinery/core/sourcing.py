"""Choose which labeling workforce tier may see a record."""

from __future__ import annotations

from collections.abc import Iterable

from refinery.core.models import Grant

TIERS = ("private", "vendor", "public")


class NotAllowed(Exception):  # noqa: N818 - name fixed by CONTRACTS section 9
    """Raised when no tier may be used; the message is the reason."""


def _check(grant: Grant, tier: str, expertise: str, exposure: str) -> str | None:
    """Return a refusal reason, or None when the tier is permitted."""
    if tier not in grant.labeling_tiers:
        return f"grant does not allow the {tier} tier"
    if tier == "public":
        if expertise != "low":
            return "public crowd is only for low-expertise tasks"
        if exposure != "excerpt":
            return "public crowd may only see excerpts"
    return None


def route(
    grant: Grant,
    expertise: str,
    exposure: str,
    setting: str = "auto",
    rule: str = "internal-first",
    available: Iterable[str] = TIERS,
    costs: dict[str, float] | None = None,
    speeds: dict[str, float] | None = None,
) -> str:
    avail = [t for t in TIERS if t in set(available)]
    if setting != "auto":
        if setting not in TIERS:
            raise NotAllowed(f"unknown workforce setting {setting!r}")
        if setting not in avail:
            raise NotAllowed(f"the {setting} tier is not set up")
        why = _check(grant, setting, expertise, exposure)
        if why:
            raise NotAllowed(why)
        return setting
    ok = [t for t in avail if _check(grant, t, expertise, exposure) is None]
    if not ok:
        raise NotAllowed("no workforce tier is both available and permitted by the grant")
    if rule == "cheapest" and costs:
        return min(ok, key=lambda t: (costs.get(t, float("inf")), TIERS.index(t)))
    if rule == "fastest" and speeds:
        return max(ok, key=lambda t: (speeds.get(t, 0.0), -TIERS.index(t)))
    return ok[0]
