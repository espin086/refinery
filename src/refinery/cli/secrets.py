"""`refinery secrets ...`: API keys in Parameter Store."""

from __future__ import annotations

import sys
from typing import Annotated, Any

import typer

from refinery.cli.common import command, err, new_app
from refinery.cli.safety import Refused
from refinery.ops import secrets as ops_secrets
from refinery.ops.context import Context

app = new_app("Gemini and Fireworks API keys (values are never printed).")
Name = Annotated[
    str, typer.Argument(help="gemini_api_key, fireworks_api_key, fireworks_account_id")
]


@command(app, "set")
def set_(
    ctx: Context,
    name: Name,
    from_stdin: Annotated[
        bool, typer.Option("--from-stdin", help="Read the value from stdin.")
    ] = False,
    value_argument: Annotated[list[str] | None, typer.Argument(hidden=True)] = None,
) -> dict[str, Any]:
    """Store a secret. The value comes from a hidden prompt or stdin, never from an argument."""
    if value_argument:  # never echo it back (a usage error would print the argument)
        err.print(
            "[red]A secret is never an argument: it would sit in your shell history. "
            "Run `refinery secrets set NAME` and type it at the hidden prompt, or use "
            "--from-stdin. Clear that history entry now.[/]"
        )
        raise typer.Exit(2)
    ops_secrets.parameter_name(ctx, name)  # reject a bad name before asking for a value
    if from_stdin:
        value = sys.stdin.read().rstrip("\r\n")
    else:
        value = typer.prompt(f"Value for {name}", hide_input=True)
    if not value:
        raise Refused("an empty value is not stored")
    return ops_secrets.set_secret(ctx, name, value)


@command(app, "list")
def list_(ctx: Context) -> dict[str, Any]:
    """Names and last change; never the values."""
    return ops_secrets.list_secrets(ctx)


@command(app, "delete")
def delete(ctx: Context, name: Name) -> dict[str, Any]:
    """Delete a secret (asks first)."""
    return ops_secrets.delete_secret(ctx, name)
