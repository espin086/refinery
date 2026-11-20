"""`refinery supplier ...`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.cli.safety import Refused
from refinery.ops import suppliers as ops_suppliers
from refinery.ops.context import Context

app = new_app("Suppliers: onboard, list, remove and restore.")


@command(app, "add")
def add(
    ctx: Context,
    name: Annotated[str, typer.Option("--name", help="The supplier's name.")],
    profile_file: Annotated[
        Path | None, typer.Option("--profile-file", help="JSON file with profile details.")
    ] = None,
) -> dict[str, Any]:
    """Create the supplier, its KMS key and its surrogate secret."""
    profile = None
    if profile_file is not None:
        try:
            profile = json.loads(profile_file.read_text())
        except (OSError, ValueError) as e:
            raise Refused(f"cannot read --profile-file: {e}") from None
        if not isinstance(profile, dict):
            raise Refused("--profile-file must hold a JSON object")
    return ops_suppliers.add_supplier(ctx, name, profile)


@command(app, "list")
def list_(ctx: Context) -> dict[str, Any]:
    """All suppliers."""
    return ops_suppliers.list_suppliers(ctx)


@command(app, "remove")
def remove(
    ctx: Context,
    supplier: Annotated[str, typer.Argument(help="Supplier id (sup_...).")],
    confirm: Annotated[str | None, typer.Option("--confirm", help="Type the stage name.")] = None,
    confirm_supplier: Annotated[
        str | None, typer.Option("--confirm-supplier", help="Type the supplier id.")
    ] = None,
) -> dict[str, Any]:
    """Disable the key now, delete it in 30 days, delete cleaned data (class 2)."""
    return ops_suppliers.remove_supplier(
        ctx, supplier, confirm=confirm, confirm_supplier=confirm_supplier
    )


@command(app, "restore")
def restore(
    ctx: Context, supplier: Annotated[str, typer.Argument(help="Supplier id.")]
) -> dict[str, Any]:
    """Undo a removal inside the 30-day window."""
    return ops_suppliers.restore_supplier(ctx, supplier)
