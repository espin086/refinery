"""`refinery fireworks`: host the tuned model on Fireworks (CONTRACTS section 16).

The default engine is a vLLM container (a supported Fireworks capability): Fireworks runs our
vLLM image, serving the official Gemma base plus the LoRA adapter. `--engine fireworks` is the
fallback that uses Fireworks' own engine.
"""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.ops import hosting as ops

app = typer.Typer(
    help="Fireworks hosting: vLLM container by default, Fireworks engine as fallback.",
    no_args_is_help=True,
)
deployments_app = typer.Typer(help="Fireworks deployments.", no_args_is_help=True)
app.add_typer(deployments_app, name="deployments")


@app.command("upload-model")
def upload_model(
    ctx: typer.Context,
    run: str = typer.Option(..., "--run", help="Training run id (trn_...)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the requests, send nothing"),
) -> None:
    """Send the run's adapter (adapter_model.safetensors + adapter_config.json only) to Fireworks."""  # noqa: E501
    c = get_ctx(ctx, dry_run=dry_run)
    emit(c, ops.upload_model(c, run))


@app.command("deploy")
def deploy(
    ctx: typer.Context,
    run: str = typer.Argument(..., help="Training run id (trn_...)"),
    engine: str = typer.Option(
        "vllm", "--engine", help="vllm (default: our vLLM container) or fireworks (own engine)"
    ),
    wait: bool = typer.Option(True, "--wait/--no-wait"),
    ttl_hours: float = typer.Option(
        None, "--ttl-hours", help="Deadline for the reaper (default from vllm.toml)"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the requests with the key redacted"
    ),
) -> None:
    """Create a deployment with a deadline. Billing starts: undeploy when done."""
    c = get_ctx(ctx, dry_run=dry_run)
    emit(c, ops.deploy(c, run, engine=engine, wait=wait, ttl_hours=ttl_hours))


@app.command("undeploy")
def undeploy(
    ctx: typer.Context,
    deployment: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Delete a deployment (class 1 action)."""
    c = get_ctx(ctx, dry_run=dry_run, yes=yes)
    emit(c, ops.undeploy(c, deployment))


@deployments_app.command("list")
def deployments_list(ctx: typer.Context) -> None:
    """Deployments with their deadlines."""
    c = get_ctx(ctx)
    emit(c, {"deployments": ops.list_deployments(c)})


@app.command("predict")
def predict(
    ctx: typer.Context,
    model: str = typer.Argument(..., help="Model id from `deploy`"),
    prompt: str = typer.Argument(...),
) -> None:
    """One chat completion through Fireworks' OpenAI-compatible API."""
    c = get_ctx(ctx)
    emit(c, ops.predict(c, model, [{"role": "user", "content": prompt}]))


@app.command("reap")
def reap(
    ctx: typer.Context,
    yes: bool = typer.Option(False, "--yes"),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Delete Refinery deployments past their deadline."""
    c = get_ctx(ctx, dry_run=dry_run, yes=yes)
    emit(c, ops.reap(c))
