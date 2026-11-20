"""Rights grants: what a supplier allows, with the sha256 of the signed agreement."""

from __future__ import annotations

import hashlib
import os
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from refinery.core.ids import new_id
from refinery.core.models import Grant
from refinery.core.sourcing import TIERS
from refinery.ops import _data, _guard, suppliers
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def add_grant(
    ctx: Context,
    supplier_id: str,
    uses: list[str] | tuple[str, ...],
    agreement_path: Any,
    *,
    starts: date | None = None,
    ends: date | None = None,
    tiers: Any = ("private",),
    pooling: bool = False,
    outside_raw_review: bool = False,
) -> dict[str, Any]:
    ctl = _data.control(ctx)
    suppliers._require(ctl, supplier_id)
    uses = [u.strip() for u in uses if u and u.strip()]
    if not uses:
        raise Refused("a grant needs at least one --use (for example `training`)")
    bad = [t for t in tiers if t not in TIERS]
    if bad:
        raise Refused(f"unknown labeling tier(s) {', '.join(bad)}; choose from {', '.join(TIERS)}")
    path = Path(agreement_path)
    if not path.is_file():
        raise Refused(f"agreement file not found: {path}")
    starts = starts or datetime.now(UTC).date()
    if ends and ends < starts:
        raise Refused("--ends is before --starts")
    grant = Grant(
        grant_id=new_id("grt", os.urandom(10), int(time.time() * 1000)),
        supplier_id=supplier_id,
        uses=uses,
        starts=starts,
        ends=ends,
        agreement_sha256=sha256_file(path),
        labeling_tiers=list(tiers),
        pooling=pooling,
        outside_raw_review=outside_raw_review,
    )
    if ctx.dry_run:
        return {"dry_run": True, "supplier_id": supplier_id, "uses": uses}
    ctl.put_grant(grant)
    ctl.audit(
        supplier_id,
        "grant-added",
        _guard.actor(),
        {"grant_id": grant.grant_id, "uses": uses, "tiers": list(tiers)},
    )
    return {
        "grant_id": grant.grant_id,
        "supplier_id": supplier_id,
        "agreement_sha256": grant.agreement_sha256,
    }


def list_grants(ctx: Context, supplier_id: str | None = None) -> dict[str, Any]:
    ctl = _data.control(ctx)
    sids = [supplier_id] if supplier_id else [s["supplier_id"] for s in ctl.list_suppliers()]
    rows = []
    for sid in sids:
        for g in ctl.list_grants(sid):
            rows.append(
                {
                    "grant_id": g.grant_id,
                    "supplier_id": sid,
                    "uses": ",".join(g.uses),
                    "starts": g.starts.isoformat(),
                    "ends": g.ends.isoformat() if g.ends else "",
                    "tiers": ",".join(g.labeling_tiers),
                    "pooling": g.pooling,
                    "revoked": g.revoked,
                }
            )
    return {"grants": rows}


def revoke_grant(ctx: Context, grant_id: str, supplier_id: str | None = None) -> dict[str, Any]:
    """Class 1."""
    ctl = _data.control(ctx)
    sids = [supplier_id] if supplier_id else [s["supplier_id"] for s in ctl.list_suppliers()]
    found = next(
        ((sid, g) for sid in sids for g in ctl.list_grants(sid) if g.grant_id == grant_id), None
    )
    if found is None:
        raise Refused(f"unknown grant {grant_id}")
    sid, g = found
    if g.revoked:
        return {"grant_id": grant_id, "revoked": True, "note": "already revoked"}
    account = _guard.check_account(ctx)
    plan = _guard.make_plan(
        ctx,
        f"grant revoke {grant_id}",
        Level.RECOVERABLE,
        account,
        [
            ("grant", f"{grant_id} of {sid}"),
            ("effect", "runs for this supplier stop at their next grant check"),
        ],
    )
    if not _guard.run_guard(ctx, plan):
        return {"dry_run": True, "grant_id": grant_id}
    ctl.revoke_grant(sid, grant_id)
    ctl.audit(sid, "grant-revoked", _guard.actor(), {"grant_id": grant_id})
    _guard.audit(ctx, plan, "revoked", sid=sid, control=ctl)
    return {"grant_id": grant_id, "supplier_id": sid, "revoked": True}
