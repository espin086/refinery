"""`refinery runs ...`."""

from __future__ import annotations

import time
from typing import Annotated, Any

import typer

from refinery.cli.common import command, err, new_app
from refinery.ops import runs as ops_runs
from refinery.ops.context import Context

app = new_app("Follow and restart pipeline runs.")
WATCH_STOP = {
    "prelabeled",
    "labeled",
    "approved",
    "published",
    "failed",
    "held",
    "no-grant",
    "integrity-failed",
}


@command(app, "list")
def list_(
    ctx: Context, supplier: Annotated[str | None, typer.Option("--supplier")] = None
) -> dict[str, Any]:
    """Runs, all or for one supplier."""
    return ops_runs.list_runs(ctx, supplier)


@command(app, "status")
def status(
    ctx: Context,
    run: Annotated[str, typer.Argument(help="Run id (run_...).")],
    watch: Annotated[bool, typer.Option("--watch", help="Follow until the run stops.")] = False,
) -> dict[str, Any]:
    """Status, shards, characters per second, recall and leaks."""
    while True:
        s = ops_runs.status(ctx, run)
        if not watch or s["status"] in WATCH_STOP:
            return s
        err.print(f"{s['status']}: {s['shards_done']}/{s['shards']} shards")
        time.sleep(10)


@command(app, "start")
def start(
    ctx: Context,
    run: Annotated[str, typer.Argument(help="Run id.")],
    from_step: Annotated[str, typer.Option("--from", help="Only `parse`.")] = "parse",
) -> dict[str, Any]:
    """Run the pipeline again for an existing upload."""
    return ops_runs.start(ctx, run, from_step)
