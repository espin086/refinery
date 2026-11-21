"""`refinery dataset ...`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.cli.common import command, new_app, split_csv
from refinery.ops import datasets as ops_datasets
from refinery.ops.context import Context

app = new_app("Publish, verify, share and export dataset versions.")
Ref = Annotated[str, typer.Argument(help="TYPE@VERSION, e.g. support-tickets@2026.12.1")]


@command(app, "publish")
def publish(
    ctx: Context,
    type_: Annotated[str, typer.Option("--type")],
    version: Annotated[str, typer.Option("--version", help="YYYY.MM.N with N >= 1")],
    runs: Annotated[str, typer.Option("--runs", help="Comma-separated run ids.")],
) -> dict[str, Any]:
    """Publish approved runs as an immutable version."""
    return ops_datasets.publish(ctx, type_, version, split_csv(runs))


@command(app, "verify")
def verify(ctx: Context, ref: Ref) -> dict[str, Any]:
    """Recompute every shard's sha256 against the manifest."""
    t, v = ops_datasets.parse_ref(ref)
    return ops_datasets.verify(ctx, t, v)


@command(app, "share")
def share(
    ctx: Context,
    ref: Ref,
    buyer: Annotated[str, typer.Option("--buyer", help="Buyer id.")],
    days: Annotated[float, typer.Option("--days")] = 7,
) -> dict[str, Any]:
    """Create a download link for a licensed buyer."""
    t, v = ops_datasets.parse_ref(ref)
    return ops_datasets.share(ctx, t, v, buyer, days)


@command(app, "export", skip=("profile",))
def export(
    ctx: Context,
    ref: Ref,
    dest: Annotated[
        str, typer.Option("--dest", help="Local directory or s3:// uri in the artifacts bucket.")
    ],
    profile: Annotated[
        str, typer.Option("--profile", help="Export profile: fireworks|default.")
    ] = "fireworks",
    split: Annotated[str, typer.Option("--split", help="train|eval")] = "train",
) -> dict[str, Any]:
    """Write one split of a version for training or hosting."""
    t, v = ops_datasets.parse_ref(ref)
    return ops_datasets.export(ctx, t, v, profile=profile, split=split, dest=dest)
