"""`refinery login`, `whoami` and the `aws` passthrough."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Annotated, Any

import typer

from refinery.cli.common import build_context, fail
from refinery.cli.safety import Refused
from refinery.ops import auth as ops_auth
from refinery.ops import terraform
from refinery.ops.context import Context


def login(ctx: Context) -> dict[str, Any]:
    """Run `aws sso login` for the profile when it uses SSO, then check the identity."""
    return ops_auth.login(ctx)


def whoami(ctx: Context) -> dict[str, Any]:
    """Profile, account, region, stage and which components are up."""
    return ops_auth.whoami(ctx)


def aws(
    typer_ctx: typer.Context,
    args: Annotated[
        list[str] | None, typer.Argument(help="Arguments for the AWS CLI, after --.")
    ] = None,
    stage: Annotated[str | None, typer.Option("--stage")] = None,
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    region: Annotated[str | None, typer.Option("--region")] = None,
) -> None:
    """Run the AWS CLI with the stage's profile and region: `refinery aws -- s3 ls`."""
    try:
        ctx = build_context(typer_ctx, stage=stage, profile=profile, region=region)
        exe = shutil.which("aws")
        if exe is None:
            raise Refused("the AWS CLI v2 is not installed (`aws` not found)")
    except Refused as e:
        raise fail(str(e)) from None
    ss = ctx.stage_settings
    prof = ss.profile or os.environ.get("AWS_PROFILE")
    cmd = [exe, *(["--profile", prof] if prof else []), "--region", ss.region, *(args or [])]
    r = subprocess.run(cmd, env=terraform.process_vars(ctx), check=False)  # noqa: S603
    raise typer.Exit(r.returncode)
