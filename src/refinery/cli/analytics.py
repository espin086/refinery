"""`refinery analytics ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app
from refinery.ops import analytics as ops_analytics
from refinery.ops.context import Context

app = new_app("Query datasets, the label ledger and run history with Athena.")


@command(app, "sync")
def sync(ctx: Context) -> dict[str, Any]:
    """Make new ledger batches and dataset versions queryable and refresh the snapshot."""
    return ops_analytics.sync(ctx)


@command(app, "queries")
def queries(ctx: Context) -> dict[str, Any]:
    """List the saved queries (the dashboard panels)."""
    return ops_analytics.queries(ctx)


@command(app, "query")
def query(
    ctx: Context,
    name: Annotated[str | None, typer.Option("--name", help="A saved query's name.")] = None,
    sql: Annotated[str | None, typer.Option("--sql", help="One SQL statement.")] = None,
    timeout: Annotated[int, typer.Option("--timeout", help="Seconds to wait.")] = 300,
) -> dict[str, Any]:
    """Run a saved query or one statement; prints rows, bytes scanned and the estimated cost."""
    return ops_analytics.query(ctx, sql=sql, name=name, timeout_s=timeout)
