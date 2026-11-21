"""`refinery model`: import and verify official base models (CONTRACTS section 20)."""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.models import security
from refinery.ops import models as ops

app = typer.Typer(
    help="Official base models: import, list, verify. Safetensors only, pinned commits.",
    no_args_is_help=True,
)


@app.command("import")
def import_cmd(
    ctx: typer.Context, spec: str = typer.Argument(..., help="REPO@COMMIT, full 40-character hash")
) -> None:
    """Download, verify (allowlist, safetensors, SHA-256) and store a base model in S3."""
    repo, rev = security.parse_spec(spec)
    c = get_ctx(ctx)
    emit(c, ops.import_model(c, repo, rev))


@app.command("list")
def list_cmd(ctx: typer.Context) -> None:
    """Imported base models."""
    c = get_ctx(ctx)
    emit(c, {"models": ops.list_models(c)})


@app.command("verify")
def verify_cmd(ctx: typer.Context, spec: str = typer.Argument(..., help="REPO@COMMIT")) -> None:
    """Re-check the S3 copy: file set, SHA-256 and safetensors headers."""
    repo, rev = security.parse_spec(spec)
    c = get_ctx(ctx)
    emit(c, ops.verify_model(c, repo, rev))


@app.command("resolve")
def resolve_cmd(ctx: typer.Context, repo: str = typer.Argument(...)) -> None:
    """Print the current commit of an allowlisted repo so you can review and pin it."""
    c = get_ctx(ctx)
    emit(c, ops.resolve_revision(repo))
