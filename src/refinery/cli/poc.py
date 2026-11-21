"""`refinery poc`: the whole proof of concept (runbook 07)."""

from __future__ import annotations

import typer

from refinery.cli._mlcommon import emit, get_ctx
from refinery.ops import poc as ops

app = typer.Typer(help="Proof of concept on public synthetic data.", no_args_is_help=True)


@app.command("download")
def download_cmd(ctx: typer.Context, dir_: str = typer.Option("poc-data/source", "--dir")) -> None:
    """Download the three public datasets at pinned checksums."""
    emit(get_ctx(ctx), {"files": ops.download(dir_)})


@app.command("prepare")
def prepare_cmd(
    ctx: typer.Context,
    dir_: str = typer.Option("poc-data/source", "--dir", help="Where `poc download` put the files"),
    out: str = typer.Option("poc-data", "--out"),
    seed: str = typer.Option(None, "--seed"),
) -> None:
    """Build the 5,882-record pool for two synthetic suppliers, with canaries, plus the recall set."""  # noqa: E501
    emit(get_ctx(ctx), ops.prepare(dir_, out, seed))


@app.command("run")
def run_cmd(
    ctx: typer.Context,
    auto: bool = typer.Option(False, "--auto", help="No browser and no people"),
    labelers: str = typer.Option("private,public", "--labelers"),
    train: bool = typer.Option(False, "--train"),
    skip_upload: bool = typer.Option(False, "--skip-upload"),
) -> None:
    """Suppliers, grants, intake, pipeline, labels, publish, canary search, train, evaluate, report."""  # noqa: E501
    c = get_ctx(ctx)
    emit(
        c,
        ops.run(
            c,
            auto=auto,
            labelers=tuple(x for x in labelers.split(",") if x),
            train=train,
            skip_upload=skip_upload,
        ),
    )


@app.command("report")
def report_cmd(ctx: typer.Context, out: str = typer.Option(None, "--out")) -> None:
    """PoC report: PASS, FAIL or NOT MEASURED for every measure."""
    c = get_ctx(ctx)
    emit(c, ops.report(c, out))


@app.command("throughput")
def throughput_cmd(ctx: typer.Context, gb: float = typer.Option(1.0, "--gb")) -> None:
    """Resample records to GB of text, ingest, and measure time to the clean zone."""
    c = get_ctx(ctx)
    emit(c, ops.throughput(c, gb))
