"""Login and identity through the AWS CLI's own profiles and SSO cache (CONTRACTS section 14)."""

from __future__ import annotations

import configparser
from pathlib import Path
from typing import Any

from refinery.ops import _guard, terraform
from refinery.ops._guard import Refused
from refinery.ops.context import Context


def aws_config_path() -> Path:
    return Path.home() / ".aws" / "config"


def profile_uses_sso(profile: str | None, path: Path | None = None) -> bool:
    p = path or aws_config_path()
    if not p.exists():
        return False
    cp = configparser.ConfigParser()
    cp.read(p)
    for section in [f"profile {profile}"] if profile and profile != "default" else ["default"]:
        if cp.has_section(section) and any(k.startswith("sso_") for k in cp[section]):
            return True
    return False


def login(ctx: Context) -> dict[str, Any]:
    prof = _guard.profile_of(ctx)
    sso = profile_uses_sso(prof)
    if sso:
        if not prof:
            raise Refused("name the SSO profile: refinery login --profile <name>")
        terraform.run(["aws", "sso", "login", "--profile", prof], stream=True)
        if ctx.stage_settings.profile != prof:
            ctx.stage_settings.profile = prof
            ctx.stage_settings.save(Path(ctx.config_dir))
    who = _guard.identity(ctx)
    return {"profile": prof or "(default)", "sso": sso, **who}


def whoami(ctx: Context) -> dict[str, Any]:
    from refinery.ops import infra

    ss = ctx.stage_settings
    out: dict[str, Any] = {
        "profile": _guard.profile_of(ctx) or "(default)",
        "region": ss.region,
        "stage": ctx.stage,
        "recorded_account": ss.account_id,
    }
    try:
        out.update(_guard.identity(ctx))
        out["logged_in"] = True
    except Refused as e:
        return {**out, "logged_in": False, "problem": str(e), "components_up": []}
    try:
        out["components_up"] = infra.components_up(ctx)
    except Exception:
        out["components_up"] = []
    return out
