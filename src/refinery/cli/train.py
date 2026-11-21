"""`refinery train`: Gemma fine-tuning on SageMaker Spot (CONTRACTS section 16)."""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.ops import training as ops

app = typer.Typer(
    help="Fine-tune Gemma (QLoRA) on a published dataset version.", no_args_is_help=True
)


@app.command("run")
def run_cmd(
    ctx: typer.Context,
    dataset: str = typer.Option(
        ..., "--dataset", help="TYPE@VERSION, for example support-tickets@2026.12.1"
    ),
    base: str = typer.Option(
        None, "--base", help="Official base repo (default from hosting/models.toml)"
    ),
    revision: str = typer.Option(
        None, "--revision", help="Pinned 40-character commit (default from models.toml)"
    ),
    instance: str = typer.Option("ml.g5.2xlarge", "--instance"),
    on_demand: bool = typer.Option(False, "--on-demand", help="Regular capacity instead of Spot"),
    max_hours: float = typer.Option(4, "--max-hours"),
    wait: bool = typer.Option(True, "--wait/--no-wait"),
    ephemeral: bool = typer.Option(
        False,
        "--ephemeral",
        help="Bring the training component up, take it down after (needs --wait)",
    ),
    backend: str = typer.Option(
        "sagemaker",
        "--backend",
        help="sagemaker (default) or fireworks (only for bases Fireworks lists as fine-tunable)",
    ),
) -> None:
    """Start a training job. Needs a published dataset and an imported base model."""
    c = get_ctx(ctx)
    emit(
        c,
        ops.run(
            c,
            dataset,
            base=base,
            revision=revision,
            instance=instance,
            on_demand=on_demand,
            max_hours=max_hours,
            ephemeral=ephemeral,
            wait=wait,
            backend=backend,
        ),
    )


@app.command("status")
def status_cmd(ctx: typer.Context, trn_id: str = typer.Argument(...)) -> None:
    """Job status."""
    c = get_ctx(ctx)
    emit(c, ops.status(c, trn_id))


@app.command("stop")
def stop_cmd(
    ctx: typer.Context,
    trn_id: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Stop a running job (recoverable: checkpoints stay in S3)."""
    c = get_ctx(ctx, dry_run=dry_run, yes=yes)
    emit(c, ops.stop(c, trn_id))


@app.command("results")
def results_cmd(ctx: typer.Context, trn_id: str = typer.Argument(...)) -> None:
    """Base and tuned accuracy (evaluation.json) and the model card."""
    c = get_ctx(ctx)
    emit(c, ops.results(c, trn_id))
