"""Per-supplier sourcing settings: who may label and by which rule."""

from __future__ import annotations

from typing import Any

from refinery.ops import _data, _guard, suppliers
from refinery.ops._guard import Refused
from refinery.ops.context import Context

WORKFORCES = ("auto", "private", "vendor", "public")
RULES = ("internal-first", "cheapest", "fastest")


def show(ctx: Context, supplier_id: str) -> dict[str, Any]:
    sup = suppliers._require(_data.control(ctx), supplier_id)
    return {"supplier_id": supplier_id, **sup.get("sourcing", {})}


def set_sourcing(
    ctx: Context,
    supplier_id: str,
    *,
    workforce: str | None = None,
    rule: str | None = None,
    redaction_site: str | None = None,
) -> dict[str, Any]:
    ctl = _data.control(ctx)
    suppliers._require(ctl, supplier_id)
    change: dict[str, Any] = {}
    if workforce is not None:
        if workforce not in WORKFORCES:
            raise Refused(f"--workforce must be one of {', '.join(WORKFORCES)}")
        change["workforce"] = workforce
    if rule is not None:
        if rule not in RULES:
            raise Refused(f"--rule must be one of {', '.join(RULES)}")
        change["rule"] = rule
    if redaction_site is not None:
        if not redaction_site.strip():
            raise Refused("--redaction-site cannot be empty")
        change["redaction_site"] = redaction_site.strip()
    if not change:
        raise Refused("nothing to set: pass --workforce, --rule or --redaction-site")
    if ctx.dry_run:
        return {"dry_run": True, "supplier_id": supplier_id, **change}
    merged = ctl.set_sourcing(supplier_id, change)
    ctl.audit(supplier_id, "sourcing-set", _guard.actor(), change)
    return {"supplier_id": supplier_id, **merged}
