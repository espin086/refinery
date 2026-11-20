"""API keys in SSM Parameter Store as SecureString (CONTRACTS section 15).

Values are fetched at the moment of use and never printed, logged or kept on disk.
"""

from __future__ import annotations

import os
import re
from typing import Any, cast

from botocore.exceptions import BotoCoreError, ClientError

from refinery.ops import _guard
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

KNOWN = ("gemini_api_key", "fireworks_api_key", "fireworks_account_id")
_NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


class SecretMissingError(Refused):
    """No value in Parameter Store or in the REFINERY_<NAME> environment variable."""


def parameter_name(ctx: Context, name: str) -> str:
    if not _NAME.fullmatch(name or ""):
        raise Refused("secret names are lowercase letters, digits and underscores")
    return f"/refinery/{ctx.stage}/secrets/{name}"


def env_name(name: str) -> str:
    return f"REFINERY_{name.upper()}"


def _ssm(ctx: Context) -> Any:
    return ctx.session.client("ssm", region_name=ctx.stage_settings.region)


def set_secret(ctx: Context, name: str, value: str) -> dict[str, Any]:
    param = parameter_name(ctx, name)
    if not value:
        raise Refused("an empty value is not stored")
    key = _guard.settings_or_refuse(ctx).extra.get("platform_kms_key_arn")
    if not key:
        raise Refused("the platform key is unknown: bring `core` up first")
    exists = True
    try:
        _ssm(ctx).get_parameter(Name=param, WithDecryption=False)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
        exists = False
    plan = None
    if exists:  # replacing a key is class 1: the old value is gone
        account = _guard.identity(ctx)["account"]
        from refinery.cli import safety

        safety.check_account(account, ctx.stage_settings.account_id)
        plan = _guard.make_plan(
            ctx,
            f"secrets set {name} (replace)",
            Level.RECOVERABLE,
            account,
            [("parameter", param), ("effect", "the current value is replaced")],
        )
        if not _guard.run_guard(ctx, plan):
            return {"dry_run": True, "name": name}
    elif ctx.dry_run:
        return {"dry_run": True, "name": name}
    _ssm(ctx).put_parameter(
        Name=param,
        Value=value,
        Type="SecureString",
        KeyId=key,
        Overwrite=True,
        Description=f"refinery {ctx.stage} secret"[:1024],
    )
    if plan is not None:
        _guard.audit(ctx, plan, "replaced")
    return {"name": name, "stored": True, "replaced": exists}


def get_secret(ctx: Context, name: str) -> str:
    """Parameter Store first; the REFINERY_<NAME> environment variable when it has nothing."""
    param = parameter_name(ctx, name)
    try:
        return cast(
            str, _ssm(ctx).get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]
        )
    except (ClientError, BotoCoreError):
        fallback = os.environ.get(env_name(name))
        if fallback:
            return fallback
        raise SecretMissingError(
            f"secret {name} is not set: run `refinery secrets set {name}` "
            f"or export {env_name(name)}"
        ) from None


def list_secrets(ctx: Context) -> dict[str, Any]:
    """Names and last change only; the stored values are never read."""
    prefix = f"/refinery/{ctx.stage}/secrets/"
    rows = []
    token = None
    while True:
        kw: dict[str, Any] = {"Path": prefix, "Recursive": True, "WithDecryption": False}
        if token:
            kw["NextToken"] = token
        r = _ssm(ctx).get_parameters_by_path(**kw)
        for p in r.get("Parameters", []):
            changed = p.get("LastModifiedDate")
            rows.append(
                {
                    "name": p["Name"].removeprefix(prefix),
                    "last_changed": changed.isoformat() if changed else "",
                }
            )
        token = r.get("NextToken")
        if not token:
            break
    return {"stage": ctx.stage, "secrets": sorted(rows, key=lambda x: x["name"])}


def delete_secret(ctx: Context, name: str) -> dict[str, Any]:
    """Class 1."""
    param = parameter_name(ctx, name)
    account = _guard.identity(ctx)["account"]
    from refinery.cli import safety

    safety.check_account(account, ctx.stage_settings.account_id)
    plan = _guard.make_plan(
        ctx, f"secrets delete {name}", Level.RECOVERABLE, account, [("parameter", param)]
    )
    if not _guard.run_guard(ctx, plan):
        return {"dry_run": True, "name": name}
    try:
        _ssm(ctx).delete_parameter(Name=param)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ParameterNotFound":
            raise
        raise Refused(f"secret {name} does not exist") from None
    _guard.audit(ctx, plan, "deleted")
    return {"name": name, "deleted": True}
