"""`refinery license ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import buyers as ops_buyers
from refinery.ops.context import Context

app = new_app("Licenses that let a buyer download versions.")


@command(app, "add")
def add(
    ctx: Context,
    buyer: Annotated[str, typer.Option("--buyer", help="Buyer id (buy_...).")],
    type_: Annotated[str, typer.Option("--type", help="Dataset type.")],
    use: Annotated[list[str], typer.Option("--use", help="Allowed use, e.g. training (repeat).")],
    versions: Annotated[str, typer.Option("--versions", help="`*` or a comma list.")] = "*",
) -> dict[str, Any]:
    """Let a buyer download versions of a dataset type."""
    return ops_buyers.add_license(ctx, buyer, type_, versions, tuple(use))
