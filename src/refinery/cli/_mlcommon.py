"""Shared helpers for the machine-learning command groups."""

from __future__ import annotations

import json
import os
from typing import Any

import typer

from refinery.ops.context import Context, make_context


def get_ctx(tctx: typer.Context, *, dry_run: bool = False, yes: bool = False) -> Context:
    """The ops Context set by the root app, or one built from REFINERY_STAGE / AWS_PROFILE."""
    c = tctx.find_root().obj if tctx is not None else None
    if not isinstance(c, Context):
        c = make_context(os.environ.get("REFINERY_STAGE", "poc"), os.environ.get("AWS_PROFILE"))
    if dry_run:
        c.dry_run = True
    if yes:
        c.assume_yes = True
    return c


def emit(ctx: Context, data: Any) -> None:
    """JSON with --json, otherwise a short readable form."""
    if ctx.json_output or not isinstance(data, dict):
        typer.echo(json.dumps(data, indent=2, default=str))
        return
    for k, v in data.items():
        if isinstance(v, dict | list):
            typer.echo(f"{k}:\n{json.dumps(v, indent=2, default=str)}")
        else:
            typer.echo(f"{k}: {v}")
