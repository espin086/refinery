"""`refinery env ...`: throwaway stages."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import stage as ops_stage
from refinery.ops.context import Context

app = new_app("Throwaway stages for testing.")
Confirm = Annotated[str | None, typer.Option("--confirm", help="Type the stage name to confirm.")]


@command(app, "create")
def create(
    ctx: Context,
    name: Annotated[str, typer.Argument(help="New stage name.")],
    prelabel_model: Annotated[str | None, typer.Option("--prelabel-model")] = None,
    alert_email: Annotated[str | None, typer.Option("--alert-email")] = None,
) -> dict[str, Any]:
    """Bring every component up on a new stage, copying the current stage's settings."""
    return ops_stage.env_create(ctx, name, prelabel_model=prelabel_model, alert_email=alert_email)


@command(app, "delete")
def delete(
    ctx: Context,
    name: Annotated[str, typer.Argument(help="Stage to delete, data included.")],
    confirm: Confirm = None,
    stop_running: Annotated[bool, typer.Option("--stop-running")] = False,
) -> dict[str, Any]:
    """Take a stage down with its data (class 2: type the stage name)."""
    return ops_stage.env_delete(ctx, name, confirm=confirm, stop_running=stop_running)
