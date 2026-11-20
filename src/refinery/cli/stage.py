"""`refinery stage ...`: stage protection."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import stage as ops_stage
from refinery.ops.context import Context

app = new_app("Protect a stage from data-loss commands.")
Confirm = Annotated[str | None, typer.Option("--confirm", help="Type the stage name to confirm.")]


@command(app, "protect")
def protect(ctx: Context) -> dict[str, Any]:
    """Refuse data-loss commands on this stage."""
    return ops_stage.protect(ctx)


@command(app, "unprotect")
def unprotect(ctx: Context, confirm: Confirm = None) -> dict[str, Any]:
    """Allow data-loss commands again (itself class 2: type the stage name)."""
    return ops_stage.unprotect(ctx, confirm=confirm)
