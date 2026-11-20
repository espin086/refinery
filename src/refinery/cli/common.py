"""Shared plumbing for the CLI: global options, context building, rendering, exit codes.

Every platform command is written as `def cmd(ctx: Context, ...) -> dict` and registered with
`@command(app, "name")`. The decorator adds the global options (`--stage`, `--config`,
`--profile`, `--region`, `--json`, `--yes`, `--dry-run`) to the command, so they work both
before and after the sub-command, builds the `Context`, turns refusals into exit code 1 and
prints the returned dict (a Rich table, or one JSON object with `--json`).
"""

from __future__ import annotations

import functools
import inspect
import json
import os
import re
import typing
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

import typer
from botocore.exceptions import BotoCoreError, ClientError, ProfileNotFound
from rich.console import Console
from rich.table import Table

from refinery.cli.safety import Refused
from refinery.config import CONFIG_DIR, Settings
from refinery.ops.context import Context, make_context

out = Console()
err = Console(stderr=True)
STAGE_RE = re.compile(r"^[a-z][a-z0-9-]{0,19}$")

# (parameter name, option declaration, help, type) for the injected global options.
_GLOBALS: tuple[tuple[str, tuple[str, ...], str, Any], ...] = (
    ("stage", ("--stage",), "Deployment stage (default poc).", str | None),
    (
        "config",
        ("--config",),
        "Deployed-config file to use instead of ~/.refinery/<stage>.json.",
        str | None,
    ),
    ("profile", ("--profile",), "AWS profile.", str | None),
    ("region", ("--region",), "AWS region.", str | None),
    ("json_output", ("--json",), "Print one JSON object.", bool),
    (
        "yes",
        ("--yes", "-y"),
        "Answer yes to a recoverable-action prompt (never to data loss).",
        bool,
    ),
    ("dry_run", ("--dry-run",), "Show what would happen and change nothing.", bool),
)


def config_dir() -> Path:
    return Path(os.environ.get("REFINERY_CONFIG_DIR") or CONFIG_DIR)


def build_context(tctx: typer.Context | None, **given: Any) -> Context:
    """Merge options given on the command with those given before it (the root callback)."""
    root = tctx.meta.get("refinery_root", {}) if tctx is not None else {}

    def pick(name: str) -> Any:
        return given.get(name) or root.get(name)

    stage = pick("stage") or "poc"
    if not STAGE_RE.fullmatch(stage):
        raise Refused(
            "stage names are lowercase letters, digits and dashes, starting with a letter"
        )
    region = pick("region")
    try:
        ctx = make_context(
            stage,
            pick("profile"),
            region,
            config_dir=config_dir(),
            json_output=bool(pick("json_output")),
            assume_yes=bool(pick("yes")),
            dry_run=bool(pick("dry_run")),
        )
    except ProfileNotFound as e:
        raise Refused(f"AWS profile not found: {e.kwargs.get('profile')}") from None
    ss = ctx.stage_settings
    if pick("profile"):
        ss.profile = pick("profile")
    if region and region != ss.region:
        if ss.account_id:
            raise Refused(
                f"stage {stage} is deployed in {ss.region}; --region {region} does not match"
            )
        ss.region = region
    cfg = pick("config")
    if cfg:
        p = Path(cfg)
        if not p.exists():
            raise Refused(f"--config file not found: {p}")
        ctx._settings = Settings.load(stage, p)
    return ctx


# -- rendering --------------------------------------------------------------------------------
def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, dict | list | tuple):
        return json.dumps(v, default=str, separators=(",", ":"))
    return str(v)


def render(result: dict[str, Any], title: str | None = None) -> None:
    """Scalars as a key/value table; each list of rows as its own table."""
    scalars = {
        k: v
        for k, v in result.items()
        if not (isinstance(v, list) and v and all(isinstance(r, dict) for r in v))
    }
    if scalars:
        t = Table(title=title, show_header=False)
        t.add_column("key", style="bold")
        t.add_column("value", overflow="fold")
        for k, v in scalars.items():
            t.add_row(k, _cell(v))
        out.print(t)
    for k, v in result.items():
        if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
            t = Table(title=k)
            cols = list(v[0])
            for c in cols:
                t.add_column(c, overflow="fold")
            for row in v:
                t.add_row(*[_cell(row.get(c)) for c in cols])
            out.print(t)


def emit(ctx: Context, result: dict[str, Any], title: str | None = None) -> None:
    if ctx.json_output:
        typer.echo(json.dumps(result, default=str))
    elif result:
        render(result, title)


def fail(message: str, code: int = 1) -> typer.Exit:
    err.print(f"[red]{message}[/]")
    return typer.Exit(code)


# -- the decorator ----------------------------------------------------------------------------
def command(
    app: typer.Typer,
    name: str | None = None,
    *,
    help: str | None = None,
    skip: tuple[str, ...] = (),
    **typer_kwargs: Any,
) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., None]]:
    """Register `fn(ctx, **options) -> dict` as a command with the global options added.

    `skip` names global options the command defines itself (`dataset export --profile`).
    """

    def deco(fn: Callable[..., dict[str, Any]]) -> Callable[..., None]:
        sig = inspect.signature(fn)
        hints = typing.get_type_hints(fn, include_extras=True)
        params = list(sig.parameters.values())[1:]  # the first parameter is the Context
        new: list[inspect.Parameter] = []
        for p in params:
            new.append(p.replace(annotation=hints.get(p.name, p.annotation), kind=p.KEYWORD_ONLY))
        new.append(
            inspect.Parameter("typer_ctx", inspect.Parameter.KEYWORD_ONLY, annotation=typer.Context)
        )
        injected = tuple(g for g in _GLOBALS if g[0] not in skip)
        for pname, decl, hlp, typ in injected:
            default = False if typ is bool else None
            new.append(
                inspect.Parameter(
                    pname,
                    inspect.Parameter.KEYWORD_ONLY,
                    default=default,
                    annotation=Annotated[
                        typ, typer.Option(*decl, help=hlp, rich_help_panel="Global options")
                    ],
                )
            )

        @functools.wraps(fn)
        def wrapper(**kw: Any) -> None:
            tctx = kw.pop("typer_ctx")
            given = {n: kw.pop(n) for n, *_ in injected}
            try:
                ctx = build_context(tctx, **given)
                result = fn(ctx, **kw)
            except typer.Exit:
                raise
            except Refused as e:
                raise fail(str(e)) from None
            except (FileNotFoundError, TimeoutError) as e:
                raise fail(f"{type(e).__name__}: {e}") from None
            except (ClientError, BotoCoreError) as e:
                raise fail(f"AWS error: {e}") from None
            except RuntimeError as e:  # TerraformError, UploadError
                raise fail(str(e)) from None
            result = result or {}
            emit(ctx, result, title=name or fn.__name__)
            if result.get("ok") is False:
                raise typer.Exit(1)

        del wrapper.__wrapped__
        wrapper.__signature__ = sig.replace(parameters=new)  # type: ignore[attr-defined]
        wrapper.__annotations__ = {p.name: p.annotation for p in new}
        app.command(name or fn.__name__.replace("_", "-"), help=help or fn.__doc__, **typer_kwargs)(
            wrapper
        )
        return wrapper

    return deco


def new_app(help: str) -> typer.Typer:
    return typer.Typer(no_args_is_help=True, add_completion=False, help=help)


def split_csv(value: str | None) -> list[str]:
    return [x.strip() for x in (value or "").split(",") if x.strip()]
