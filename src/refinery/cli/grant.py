"""`refinery grant ...` and `refinery sourcing ...`."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app, split_csv
from refinery.cli.safety import Refused
from refinery.ops import grants as ops_grants
from refinery.ops.context import Context

app = new_app("Rights grants: what a supplier allows.")

Supplier = Annotated[str, typer.Option("--supplier", help="Supplier id (sup_...).")]


def _date(value: str | None, flag: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise Refused(f"{flag} must be a date like 2026-12-31") from None


@command(app, "add")
def add(
    ctx: Context,
    supplier: Supplier,
    use: Annotated[list[str], typer.Option("--use", help="Allowed use, e.g. training (repeat).")],
    agreement: Annotated[Path, typer.Option("--agreement", help="The signed agreement file.")],
    starts: Annotated[
        str | None, typer.Option("--starts", help="YYYY-MM-DD (default today).")
    ] = None,
    ends: Annotated[str | None, typer.Option("--ends", help="YYYY-MM-DD.")] = None,
    tiers: Annotated[
        str, typer.Option("--tiers", help="Labeling tiers: private,vendor,public.")
    ] = "private",
    pooling: Annotated[bool, typer.Option("--pooling")] = False,
    outside_raw_review: Annotated[bool, typer.Option("--outside-raw-review")] = False,
) -> dict[str, Any]:
    """Record a grant with the sha256 of the agreement."""
    return ops_grants.add_grant(
        ctx,
        supplier,
        use,
        agreement,
        starts=_date(starts, "--starts"),
        ends=_date(ends, "--ends"),
        tiers=tuple(split_csv(tiers)),
        pooling=pooling,
        outside_raw_review=outside_raw_review,
    )


@command(app, "list")
def list_(
    ctx: Context, supplier: Annotated[str | None, typer.Option("--supplier")] = None
) -> dict[str, Any]:
    """Grants, all or for one supplier."""
    return ops_grants.list_grants(ctx, supplier)


@command(app, "revoke")
def revoke(
    ctx: Context,
    grant_id: Annotated[str, typer.Argument(help="Grant id (grt_...).")],
    supplier: Annotated[str | None, typer.Option("--supplier")] = None,
) -> dict[str, Any]:
    """Revoke a grant (asks first)."""
    return ops_grants.revoke_grant(ctx, grant_id, supplier)
