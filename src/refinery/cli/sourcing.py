"""`refinery sourcing ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import sourcing as ops_sourcing
from refinery.ops.context import Context

app = new_app("Who may label a supplier's data, and by which rule.")
Supplier = Annotated[str, typer.Option("--supplier", help="Supplier id (sup_...).")]


@command(app, "show")
def show(ctx: Context, supplier: Supplier) -> dict[str, Any]:
    """Current sourcing settings."""
    return ops_sourcing.show(ctx, supplier)


@command(app, "set")
def set_(
    ctx: Context,
    supplier: Supplier,
    workforce: Annotated[
        str | None, typer.Option("--workforce", help="auto|private|vendor|public")
    ] = None,
    rule: Annotated[
        str | None, typer.Option("--rule", help="internal-first|cheapest|fastest")
    ] = None,
    redaction_site: Annotated[str | None, typer.Option("--redaction-site")] = None,
) -> dict[str, Any]:
    """Change sourcing settings."""
    return ops_sourcing.set_sourcing(
        ctx, supplier, workforce=workforce, rule=rule, redaction_site=redaction_site
    )
