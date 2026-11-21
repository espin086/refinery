"""`refinery eval`: tuned model versus frontier model on the same held-out records."""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.ops import evaluation as ops

app = typer.Typer(
    help="Evaluate tuned Gemma (Fireworks, vLLM) against Gemini and optionally Claude.",
    no_args_is_help=True,
)


@app.command("run")
def run_cmd(
    ctx: typer.Context,
    dataset: str = typer.Option(..., "--dataset"),
    models: str = typer.Option(
        "tuned-fireworks,gemini", "--models", help="tuned-fireworks, gemini, claude-bedrock"
    ),
    records: int = typer.Option(500, "--records"),
    run: str = typer.Option(None, "--run", help="Training run to serve for tuned-fireworks"),
    keep: bool = typer.Option(
        False, "--keep", help="Leave the Fireworks deployment up (billing continues)"
    ),
    engine: str = typer.Option("vllm", "--engine"),
) -> None:
    """Deploys the tuned model if needed and undeploys it afterwards unless --keep."""
    c = get_ctx(ctx)
    emit(
        c,
        ops.run(
            c,
            dataset,
            models=tuple(m.strip() for m in models.split(",") if m.strip()),
            records=records,
            trn_id=run,
            keep=keep,
            engine=engine,
        ),
    )


@app.command("results")
def results_cmd(ctx: typer.Context, eval_id: str = typer.Argument(...)) -> None:
    """Stored summary of an evaluation."""
    c = get_ctx(ctx)
    emit(c, ops.results(c, eval_id))


@app.command("judge")
def judge_cmd(
    ctx: typer.Context,
    eval_id: str = typer.Argument(...),
    judge_model: str = typer.Option(..., "--judge-model", help="Claude model id on Bedrock"),
    confirm_cost: bool = typer.Option(
        False, "--confirm-cost", help="Start the Bedrock job (judge tokens are billed)"
    ),
) -> None:
    """Optional LLM-as-a-judge for generative tasks; not needed for classification."""
    c = get_ctx(ctx)
    emit(c, ops.judge(c, eval_id, judge_model=judge_model, confirm_cost=confirm_cost))
