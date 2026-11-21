"""`refinery intake ...` and the operator upload `refinery ingest`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import intake as ops_intake
from refinery.ops.context import Context

app = new_app("One-time upload links for suppliers.")


@command(app, "create")
def create(
    ctx: Context,
    supplier: Annotated[str, typer.Option("--supplier", help="Supplier id (sup_...).")],
    type_: Annotated[str, typer.Option("--type", help="Dataset type, e.g. support-tickets.")],
    max_gb: Annotated[float, typer.Option("--max-gb")] = 20,
    expires_days: Annotated[float, typer.Option("--expires-days")] = 7,
) -> dict[str, Any]:
    """Create a run and a one-time upload link to send the supplier."""
    return ops_intake.create_intake(ctx, supplier, type_, max_gb=max_gb, expires_days=expires_days)


@command(app, "revoke")
def revoke(
    ctx: Context, run: Annotated[str, typer.Option("--run", help="Run id.")]
) -> dict[str, Any]:
    """Revoke a run's upload link (asks first)."""
    return ops_intake.revoke_intake(ctx, run)


def ingest(
    ctx: Context,
    file: Annotated[Path, typer.Argument(help="File to upload.")],
    supplier: Annotated[str, typer.Option("--supplier")],
    type_: Annotated[str, typer.Option("--type")],
) -> dict[str, Any]:
    """Operator upload without a browser."""
    return ops_intake.ingest_file(ctx, file, supplier, type_)
