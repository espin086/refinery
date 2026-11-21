"""Command-line entry point. Sub-apps live in refinery.cli.* modules (CONTRACTS section 12)."""

from __future__ import annotations

from importlib import import_module
from typing import Annotated, Any

import typer

from refinery.__about__ import __version__
from refinery.cli import (
    analytics,
    auth,
    buyer,
    dataset,
    env,
    grant,
    infra,
    intake,
    label,
    license,
    review,
    runs,
    secrets,
    sourcing,
    stage,
    supplier,
)
from refinery.cli import doctor as doctor_cli
from refinery.cli.common import build_context, command
from refinery.cli.safety import Refused
from refinery.core.keys import Zone  # noqa: F401  (adapter imports core, never the reverse)
from refinery.ops import infra as ops_infra
from refinery.ops.context import Context

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="Refinery: PII removal, labeling and training datasets on AWS.",
)

# Platform command groups.
for _name, _module in (
    ("infra", infra),
    ("env", env),
    ("stage", stage),
    ("secrets", secrets),
    ("supplier", supplier),
    ("grant", grant),
    ("sourcing", sourcing),
    ("intake", intake),
    ("runs", runs),
    ("label", label),
    ("review", review),
    ("buyer", buyer),
    ("license", license),
    ("dataset", dataset),
    ("analytics", analytics),
):
    app.add_typer(_module.app, name=_name)

# Machine-learning groups come from another module set; a missing module is skipped silently.
for _name in ("model", "train", "fireworks", "eval", "report", "poc"):
    try:
        _mod = import_module(f"refinery.cli.{_name}")
    except ModuleNotFoundError as _e:
        if _e.name != f"refinery.cli.{_name}":
            raise
        continue
    app.add_typer(_mod.app, name=_name)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    tctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version_callback, is_eager=True, help="Print the version."
        ),
    ] = False,
    stage: Annotated[
        str | None, typer.Option("--stage", help="Deployment stage (default poc).")
    ] = None,
    config: Annotated[str | None, typer.Option("--config", help="Deployed-config file.")] = None,
    profile: Annotated[str | None, typer.Option("--profile", help="AWS profile.")] = None,
    region: Annotated[str | None, typer.Option("--region", help="AWS region.")] = None,
    json_output: Annotated[bool, typer.Option("--json", help="Print one JSON object.")] = False,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Answer yes to recoverable prompts.")
    ] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Show what would happen; change nothing.")
    ] = False,
) -> None:
    """refinery command line."""
    given = {
        "stage": stage, "config": config, "profile": profile, "region": region,
        "json_output": json_output, "yes": yes, "dry_run": dry_run,
    }  # fmt: skip
    tctx.meta["refinery_root"] = given
    # The machine-learning groups read the Context from the root object. A bad option is
    # reported by the command itself, so a failure here (for example an unknown AWS profile)
    # only leaves the object unset.
    try:
        tctx.obj = build_context(None, **given)
    except Refused:
        tctx.obj = None


# -- top-level commands --------------------------------------------------------------------------
@command(app, "deploy")
def deploy(
    ctx: Context,
    prelabel_model: Annotated[str | None, typer.Option("--prelabel-model")] = None,
    alert_email: Annotated[str | None, typer.Option("--alert-email")] = None,
    labeler_email: Annotated[list[str] | None, typer.Option("--labeler-email")] = None,
    budget: Annotated[float | None, typer.Option("--budget")] = None,
) -> dict[str, Any]:
    """Same as `infra up all`."""
    return ops_infra.up(
        ctx,
        ["all"],
        prelabel_model=prelabel_model,
        alert_email=alert_email,
        labeler_emails=labeler_email,
        budget=budget,
    )


@command(app, "destroy")
def destroy(
    ctx: Context,
    include_data: Annotated[bool, typer.Option("--include-data")] = False,
    confirm: Annotated[str | None, typer.Option("--confirm", help="Type the stage name.")] = None,
    stop_running: Annotated[bool, typer.Option("--stop-running")] = False,
) -> dict[str, Any]:
    """Same as `infra down all`."""
    return ops_infra.down(
        ctx, ["all"], include_data=include_data, confirm=confirm, stop_running=stop_running
    )


command(app, "login")(auth.login)
command(app, "whoami")(auth.whoami)
command(app, "doctor")(doctor_cli.doctor)
command(app, "ingest")(intake.ingest)
app.command(
    "aws",
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)(auth.aws)
