"""`refinery review ...`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import review as ops_review
from refinery.ops.context import Context

app = new_app("Supplier review and approval.")
Run = Annotated[str, typer.Option("--run", help="Run id (run_...).")]


@command(app, "export")
def export(
    ctx: Context,
    run: Run,
    out: Annotated[Path, typer.Option("--out", help="Directory for the review package.")],
) -> dict[str, Any]:
    """Write a sample of cleaned records and the scorecard."""
    return ops_review.export(ctx, run, out)


@command(app, "approve")
def approve(
    ctx: Context,
    run: Run,
    by: Annotated[str, typer.Option("--by", help="Who at the supplier approved.")],
) -> dict[str, Any]:
    """Record the supplier's approval of the sample."""
    return ops_review.approve(ctx, run, by)
