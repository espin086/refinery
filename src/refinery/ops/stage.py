"""Stage settings: protect, unprotect, throwaway environments."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import boto3

from refinery.ops import _guard, infra
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context, StageSettings


def protect(ctx: Context) -> dict[str, Any]:
    ss = ctx.stage_settings
    if ctx.dry_run:
        return {"dry_run": True, "stage": ctx.stage, "protected": True}
    ss.protected = True
    ss.save(Path(ctx.config_dir))
    return {"stage": ctx.stage, "protected": True}


def unprotect(ctx: Context, *, confirm: str | None = None) -> dict[str, Any]:
    """Class 2: lifting protection needs the typed stage name, even while protected."""
    ss = ctx.stage_settings
    if not ss.protected:
        return {"stage": ctx.stage, "protected": False, "note": "was not protected"}
    account = ss.account_id or "(not deployed)"
    plan = _guard.make_plan(
        ctx,
        f"stage unprotect {ctx.stage}",
        Level.DATA_LOSS,
        account,
        [("effect", "data-loss commands on this stage become possible again")],
    )
    if not _guard.run_guard(ctx, plan, confirm=confirm, protected=False):
        return {"dry_run": True, "stage": ctx.stage}
    ss.protected = False
    ss.save(Path(ctx.config_dir))
    _guard.audit(ctx, plan, "unprotected")
    return {"stage": ctx.stage, "protected": False}


def _child(ctx: Context, name: str) -> Context:
    if name == ctx.stage:
        raise Refused("pick a new stage name; this is the current stage")
    if not name.replace("-", "").isalnum() or not name[0].isalpha() or len(name) > 20:
        raise Refused("stage names are letters, digits and dashes, starting with a letter")
    ss = copy.deepcopy(ctx.stage_settings)
    ss.stage, ss.account_id, ss.protected = name, None, False
    child = Context(
        stage=name,
        stage_settings=ss,
        session=boto3.Session(profile_name=ctx.stage_settings.profile, region_name=ss.region),
        config_dir=ctx.config_dir,
        json_output=ctx.json_output,
        assume_yes=ctx.assume_yes,
        dry_run=ctx.dry_run,
    )
    return child


def env_create(ctx: Context, name: str, **overrides: Any) -> dict[str, Any]:
    """A throwaway stage: every component up, settings copied from the current stage."""
    child = _child(ctx, name)
    if StageSettings.path(name, Path(ctx.config_dir)).exists():
        raise Refused(
            f"stage {name} already exists; pick another name or `refinery env delete {name}`"
        )
    res = infra.up(child, ["all"], **overrides)
    return {"stage": name, **res}


def env_delete(
    ctx: Context, name: str, *, confirm: str | None = None, stop_running: bool = False
) -> dict[str, Any]:
    """Class 2: every component down with its data. The stage name is typed to confirm."""
    ss = StageSettings.load(name, Path(ctx.config_dir))
    child = Context(
        stage=name,
        stage_settings=ss,
        session=boto3.Session(profile_name=ss.profile, region_name=ss.region),
        config_dir=ctx.config_dir,
        json_output=ctx.json_output,
        assume_yes=ctx.assume_yes,
        dry_run=ctx.dry_run,
    )
    return infra.down(child, ["all"], include_data=True, confirm=confirm, stop_running=stop_running)
