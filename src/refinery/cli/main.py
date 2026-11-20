"""Command-line entry point. Subcommand groups are added in refinery.cli.* modules."""

from __future__ import annotations

import typer

from refinery.__about__ import __version__
from refinery.core.keys import Zone  # noqa: F401  (adapter imports core, never the reverse)

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Refinery: PII removal, labeling and training datasets on AWS.")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", callback=_version_callback, is_eager=True, help="Print the version and exit."),
) -> None:
    """refinery command line."""
