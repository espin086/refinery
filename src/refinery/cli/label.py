"""`refinery label ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import labeling as ops_labeling
from refinery.ops.context import Context

app = new_app("Human verification of AI pre-labels.")
Run = Annotated[str, typer.Option("--run", help="Run id (run_...).")]


@command(app, "verify")
def verify(
    ctx: Context,
    run: Run,
    workforce: Annotated[
        str, typer.Option("--workforce", help="auto|private|vendor|public")
    ] = "auto",
    records: Annotated[
        int | None, typer.Option("--records", help="How many records to check.")
    ] = None,
    audit_fraction: Annotated[float, typer.Option("--audit-fraction")] = 0.02,
    threshold: Annotated[
        float, typer.Option("--threshold", help="Pre-label confidence below this goes to people.")
    ] = 0.8,
    price_usd: Annotated[
        float | None, typer.Option("--price-usd", help="Price per task (public tier).")
    ] = None,
) -> dict[str, Any]:
    """Build the verification set and start a Ground Truth job."""
    return ops_labeling.verify(
        ctx, run, workforce=workforce, records=records, audit_fraction=audit_fraction,
        threshold=threshold, price_usd=price_usd,
    )  # fmt: skip


@command(app, "status")
def status(
    ctx: Context, job: Annotated[str, typer.Argument(help="Job id (job_...).")]
) -> dict[str, Any]:
    """Job progress."""
    return ops_labeling.status(ctx, job)


@command(app, "consolidate")
def consolidate(ctx: Context, run: Run) -> dict[str, Any]:
    """Merge model and human judgments into the label ledger and the records."""
    return ops_labeling.consolidate(ctx, run)


@command(app, "stop")
def stop(ctx: Context, job: Annotated[str, typer.Argument(help="Job id.")]) -> dict[str, Any]:
    """Stop a labeling job (asks first)."""
    return ops_labeling.stop_job(ctx, job)
