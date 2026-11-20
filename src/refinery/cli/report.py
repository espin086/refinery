"""`refinery report`: end-to-end cost and value report."""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.ops import report as ops

app = typer.Typer(
    help="Cost and value report from usage, a sourced price table and AWS actuals.",
    no_args_is_help=True,
)


@app.command("build")
def build_cmd(
    ctx: typer.Context,
    volume: float = typer.Option(1_000_000, "--volume", help="Projected requests per month"),
    out: str = typer.Option(None, "--out", help="Output directory"),
    eval_id: str = typer.Option(None, "--eval", help="Use this evaluation (default: latest)"),
) -> None:
    """Write report.json and report.md."""
    c = get_ctx(ctx)
    r = ops.build(c, volume=volume, out_dir=out, eval_id=eval_id)
    emit(
        c,
        {
            "out_dir": r["out_dir"],
            "total_estimate_usd": r["report"]["total_estimate_usd"],
            "unverified_prices": r["report"]["unverified_prices"],
        },
    )


@app.command("draft")
def draft_cmd(
    ctx: typer.Context,
    report_dir: str = typer.Argument(...),
    with_bedrock: bool = typer.Option(
        False, "--with-bedrock", help="Write draft.md with a Claude model on Bedrock"
    ),
    model: str = typer.Option(None, "--model"),
) -> None:
    """Narrative draft; without --with-bedrock writes draft-prompt.md for Claude locally."""
    c = get_ctx(ctx)
    emit(c, ops.draft(c, report_dir, with_bedrock=with_bedrock, model=model))
