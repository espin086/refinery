"""`refinery buyer ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import buyers as ops_buyers
from refinery.ops.context import Context

app = new_app("Buyers of published datasets.")


@command(app, "add")
def add(ctx: Context, name: Annotated[str, typer.Argument(help="Buyer name.")]) -> dict[str, Any]:
    """Create a buyer."""
    return ops_buyers.add_buyer(ctx, name)
