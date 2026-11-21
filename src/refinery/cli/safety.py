"""The single gate for destructive actions (docs/dev/CONTRACTS.md section 13).

Every command that deletes, stops, revokes or overwrites calls `guard()` first.
"""

from __future__ import annotations

import gzip
import json
import time
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

console = Console(stderr=True)


class Level(IntEnum):
    RECOVERABLE = 1
    DATA_LOSS = 2


@dataclass
class Plan:
    """What is about to happen, shown before any prompt."""

    action: str
    level: Level
    stage: str
    account_id: str
    region: str
    profile: str | None
    items: list[tuple[str, str]] = field(default_factory=list)  # (what, detail)
    data_lost: list[tuple[str, str]] = field(default_factory=list)  # (resource, size)
    also_stops: list[str] = field(default_factory=list)
    supplier_id: str | None = None


class Refused(Exception):  # noqa: N818 (name fixed by CONTRACTS section 13)
    """A guard refused the action. The message says why and what to do."""


def check_account(live_account: str, recorded_account: str | None) -> None:
    if recorded_account and live_account != recorded_account:
        raise Refused(
            f"wrong AWS account: you are in {live_account} but stage is deployed in "
            f"{recorded_account}. Switch profile (refinery login --profile ...) and retry."
        )


def check_running(running: list[str], stop_running: bool) -> None:
    if running and not stop_running:
        raise Refused(
            "work is still running: "
            + ", ".join(running)
            + ". Wait for it, or pass --stop-running to stop it first."
        )


def show(plan: Plan) -> None:
    t = Table(
        title=f"{plan.action} (level {int(plan.level)}: "
        f"{'data loss' if plan.level is Level.DATA_LOSS else 'recoverable'})"
    )
    t.add_column("What")
    t.add_column("Detail")
    t.add_row("AWS account", plan.account_id)
    t.add_row("Region", plan.region)
    t.add_row("Profile", plan.profile or "(default)")
    t.add_row("Stage", plan.stage)
    for what, detail in plan.items:
        t.add_row(what, detail)
    for name in plan.also_stops:
        t.add_row("Stops first", name)
    for res, size in plan.data_lost:
        t.add_row("[bold red]Data deleted[/]", f"{res}: {size}")
    console.print(t)


def guard(
    plan: Plan,
    *,
    protected: bool,
    assume_yes: bool,
    confirm: str | None,
    confirm_supplier: str | None,
    dry_run: bool,
    interactive: bool = True,
) -> bool:
    """Return True to proceed, False for a dry run. Raises Refused when a guard says no."""
    show(plan)
    if dry_run:
        console.print("[yellow]Dry run: nothing changed.[/]")
        return False
    if plan.level is Level.DATA_LOSS:
        if protected:
            raise Refused(
                f"stage {plan.stage} is protected; run `refinery stage unprotect "
                f"{plan.stage}` first (itself a data-loss action)."
            )
        if confirm is not None:
            if confirm != plan.stage:
                raise Refused("--confirm does not match the stage name")
            if plan.supplier_id and confirm_supplier != plan.supplier_id:
                raise Refused("--confirm-supplier does not match the supplier id")
            return True
        if assume_yes:
            raise Refused("--yes is not enough for a data-loss action; pass --confirm <stage>")
        if not interactive:
            raise Refused("data-loss action needs a typed confirmation (--confirm <stage>)")
        typed = typer.prompt(f"Type the stage name ({plan.stage}) to confirm")
        if typed != plan.stage:
            raise Refused("confirmation did not match; nothing changed")
        if plan.supplier_id:
            typed = typer.prompt(f"Type the supplier id ({plan.supplier_id}) to confirm")
            if typed != plan.supplier_id:
                raise Refused("confirmation did not match; nothing changed")
        return True
    if assume_yes:
        return True
    if not interactive:
        raise Refused("needs confirmation; pass --yes")
    return typer.confirm("Proceed?", default=False)


def audit_local(config_dir: Path, plan: Plan, outcome: str) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)
    p = config_dir / "audit.log"
    line = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "action": plan.action,
        "level": int(plan.level),
        "stage": plan.stage,
        "account": plan.account_id,
        "region": plan.region,
        "items": plan.items,
        "data_lost": plan.data_lost,
        "outcome": outcome,
    }
    with p.open("a") as f:
        f.write(json.dumps(line) + "\n")
    return p


def backup_items(config_dir: Path, stage: str, items: list[dict[str, Any]]) -> Path:
    """Write a control-table export before a data-loss action."""
    d = config_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{stage}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.jsonl.gz"
    with gzip.open(p, "wt") as f:
        for it in items:
            f.write(json.dumps(it, default=str) + "\n")
    return p
