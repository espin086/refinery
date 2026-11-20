"""Plumbing shared by the platform ops: identity, the safety gate, audit trail.

Every destructive op builds a `safety.Plan` and calls `run_guard`; nothing else decides whether
an action may proceed (CONTRACTS section 13).
"""

from __future__ import annotations

import contextlib
import getpass
import os
import sys
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from refinery.cli import safety
from refinery.cli.safety import Level as Level
from refinery.cli.safety import Plan
from refinery.cli.safety import Refused as Refused
from refinery.config import Settings
from refinery.ops.context import Context


def actor() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "unknown"


def profile_of(ctx: Context) -> str | None:
    """The AWS profile in force: the stage's remembered one, else AWS_PROFILE, else the default."""
    return ctx.stage_settings.profile or os.environ.get("AWS_PROFILE") or None


def interactive() -> bool:
    return sys.stdin.isatty()


def identity(ctx: Context) -> dict[str, Any]:
    """Live AWS identity from STS. Refuses with a login hint when there are no credentials."""
    try:
        r = ctx.session.client("sts").get_caller_identity()
    except (BotoCoreError, ClientError) as e:
        prof = ctx.stage_settings.profile or "<profile>"
        raise Refused(
            f"cannot read the AWS identity ({type(e).__name__}). "
            f"Run `refinery login --profile {prof}` and retry."
        ) from None
    return {"account": r["Account"], "arn": r["Arn"]}


def check_account(ctx: Context) -> str:
    """Wrong-account guard: the live account must match the one recorded for the stage."""
    live: str = identity(ctx)["account"]
    safety.check_account(live, ctx.stage_settings.account_id)
    return live


def settings_or_refuse(ctx: Context) -> Settings:
    try:
        return ctx.settings
    except (FileNotFoundError, KeyError):
        raise Refused(
            f"stage {ctx.stage} is not deployed (no usable {ctx.outputs_path}). "
            "Run `refinery deploy` (or `refinery infra up core`) first."
        ) from None


def make_plan(
    ctx: Context,
    action: str,
    level: Level,
    account: str,
    items: list[tuple[str, str]] | None = None,
    *,
    data_lost: list[tuple[str, str]] | None = None,
    also_stops: list[str] | None = None,
    supplier_id: str | None = None,
) -> Plan:
    ss = ctx.stage_settings
    return Plan(
        action=action,
        level=level,
        stage=ctx.stage,
        account_id=account,
        region=ss.region,
        profile=profile_of(ctx),
        items=list(items or []),
        data_lost=list(data_lost or []),
        also_stops=list(also_stops or []),
        supplier_id=supplier_id,
    )


def run_guard(
    ctx: Context,
    plan: Plan,
    *,
    confirm: str | None = None,
    confirm_supplier: str | None = None,
    protected: bool | None = None,
) -> bool:
    """True to proceed; False for a dry run. Raises `Refused` when a guard says no."""
    return safety.guard(
        plan,
        protected=ctx.stage_settings.protected if protected is None else protected,
        assume_yes=ctx.assume_yes,
        confirm=confirm,
        confirm_supplier=confirm_supplier,
        dry_run=ctx.dry_run,
        interactive=interactive(),
    )


def audit(
    ctx: Context,
    plan: Plan,
    outcome: str,
    *,
    sid: str = "_platform",
    detail: dict[str, Any] | None = None,
    control: Any = None,
) -> None:
    """Local audit line plus a control-table audit event (when the table still exists)."""
    safety.audit_local(Path(ctx.config_dir), plan, outcome)
    try:
        if control is None:
            from refinery.aws.control import Control

            control = Control(ctx.settings, ctx.session)
        with contextlib.suppress(Exception):
            control.audit(
                sid,
                plan.action.replace(" ", "-")[:60],
                actor(),
                {
                    "outcome": outcome,
                    "level": int(plan.level),
                    "items": plan.items,
                    **(detail or {}),
                },
            )
    except Exception:
        return
