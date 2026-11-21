"""`refinery infra ...`: bring components up and down."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import infra as ops_infra
from refinery.ops.context import Context

app = new_app(
    "Bring platform components up and down: core, observability, ingestion, labeling, training."
)

Components = Annotated[list[str], typer.Argument(help="A component, several, or `all`.")]
PrelabelModel = Annotated[
    str | None,
    typer.Option("--prelabel-model", help="Bedrock model or inference profile id for pre-labels."),
]
AlertEmail = Annotated[
    str | None, typer.Option("--alert-email", help="Address for alarms and the budget.")
]
LabelerEmails = Annotated[
    list[str] | None,
    typer.Option("--labeler-email", help="A private labeler's email (repeat for more)."),
]
Budget = Annotated[float | None, typer.Option("--budget", help="Monthly budget in USD.")]
IncludeData = Annotated[
    bool, typer.Option("--include-data", help="Also delete core's data (buckets, table).")
]
Confirm = Annotated[
    str | None, typer.Option("--confirm", help="Type the stage name to confirm data loss.")
]
StopRunning = Annotated[
    bool, typer.Option("--stop-running", help="Stop running executions and jobs first.")
]


@command(app, "status")
def status(ctx: Context) -> dict[str, Any]:
    """Each component: up or down, resources, last apply, idle cost."""
    return ops_infra.status(ctx)


@command(app, "plan")
def plan(ctx: Context, components: Components) -> dict[str, Any]:
    """Terraform plan for a component or all; nothing is applied."""
    return ops_infra.plan(ctx, components)


@command(app, "up")
def up(
    ctx: Context,
    components: Components,
    prelabel_model: PrelabelModel = None,
    alert_email: AlertEmail = None,
    labeler_email: LabelerEmails = None,
    budget: Budget = None,
) -> dict[str, Any]:
    """Apply components in order. Settings given here are remembered for the stage."""
    return ops_infra.up(
        ctx,
        components,
        prelabel_model=prelabel_model,
        alert_email=alert_email,
        labeler_emails=labeler_email,
        budget=budget,
    )


@command(app, "down")
def down(
    ctx: Context,
    components: Components,
    include_data: IncludeData = False,
    confirm: Confirm = None,
    stop_running: StopRunning = False,
) -> dict[str, Any]:
    """Destroy components in reverse order. `core` needs --include-data and a typed confirmation."""
    return ops_infra.down(
        ctx, components, include_data=include_data, confirm=confirm, stop_running=stop_running
    )
