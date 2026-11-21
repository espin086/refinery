"""Terraform driver: bootstrap, per-component init/plan/apply/destroy, outputs.

All process execution goes through `_exec`, so tests replace one function. Nothing here decides
whether an action is allowed; `ops.infra` calls the safety gate first.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from botocore.exceptions import ClientError

from refinery.cli.safety import Refused
from refinery.ops.context import Context

STACK_ORDER = ("core", "observability", "ingestion", "labeling", "training", "analytics")
LAMBDA_COMPONENTS = frozenset({"ingestion", "labeling", "training"})
MIN_TERRAFORM = (1, 10)
REPO_ROOT = Path(__file__).resolve().parents[3]


class TerraformError(RuntimeError):
    """A terraform or aws subprocess failed; the message ends with the tail of its stderr."""


def _exec(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    envvars: dict[str, Any] | None = None,
    stream: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a command. `stream` shows its output live on stderr (long applies)."""
    if stream:
        return subprocess.run(  # noqa: S603
            cmd, cwd=cwd, env=envvars, text=True, stdout=sys.stderr, stderr=sys.stderr, check=False
        )
    return subprocess.run(  # noqa: S603
        cmd, cwd=cwd, env=envvars, text=True, capture_output=True, check=False
    )


def run(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    envvars: dict[str, Any] | None = None,
    stream: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        r = _exec(cmd, cwd=cwd, envvars=envvars, stream=stream)
    except FileNotFoundError:
        raise Refused(f"`{cmd[0]}` is not installed or not on PATH") from None
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").strip().splitlines()[-12:])
        raise TerraformError(f"`{' '.join(cmd[:4])} ...` failed (exit {r.returncode})\n{tail}")
    return r


# -- locations --------------------------------------------------------------------------------
def infra_dir() -> Path:
    return Path(os.environ.get("REFINERY_INFRA_DIR") or REPO_ROOT / "infra")


def stack_dir(component: str) -> Path:
    return infra_dir() / "stacks" / component


def state_bucket(account: str, region: str) -> str:
    return f"refinery-tfstate-{account}-{region}"


def state_key(stage: str, component: str) -> str:
    return f"refinery/{stage}/{component}.tfstate"


def workdir(ctx: Context) -> Path:
    d = Path(ctx.config_dir) / "tf" / ctx.stage
    d.mkdir(parents=True, exist_ok=True)
    return d


def bootstrap_dir(ctx: Context, account: str) -> Path:
    return Path(ctx.config_dir) / "bootstrap" / f"{account}-{ctx.stage_settings.region}"


def process_vars(ctx: Context, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Variables for terraform and aws subprocesses: the stage's profile and region."""
    base = dict(os.environ)
    ss = ctx.stage_settings
    if ss.profile:
        base["AWS_PROFILE"] = ss.profile
    base["AWS_REGION"] = base["AWS_DEFAULT_REGION"] = ss.region
    cache = Path(ctx.config_dir) / "plugin-cache"  # one provider download shared by all stacks
    cache.mkdir(parents=True, exist_ok=True)
    base.setdefault("TF_PLUGIN_CACHE_DIR", str(cache))
    base["TF_IN_AUTOMATION"] = "1"
    base["TF_INPUT"] = "0"
    base.update(extra or {})
    return base


# -- tooling ----------------------------------------------------------------------------------
def terraform_version() -> tuple[int, ...]:
    r = run(["terraform", "version", "-json"])
    try:
        v = json.loads(r.stdout)["terraform_version"]
    except (ValueError, KeyError):
        m = re.search(r"v(\d+)\.(\d+)\.(\d+)", r.stdout or "")
        if not m:
            raise TerraformError("cannot read the terraform version") from None
        v = ".".join(m.groups())
    return tuple(int(p) for p in v.split(".")[:3])


def require_terraform() -> tuple[int, ...]:
    v = terraform_version()
    if v < MIN_TERRAFORM:
        have = ".".join(map(str, v))
        raise Refused(f"terraform {have} is too old: 1.10 or later is needed for S3 state locking")
    return v


def build_lambda_zip() -> Path:
    """Run scripts/build_lambda.py (source checkout only) and return the zip path."""
    script = REPO_ROOT / "scripts" / "build_lambda.py"
    if not script.exists():
        raise Refused("scripts/build_lambda.py not found: run refinery from a source checkout")
    spec = importlib.util.spec_from_file_location("refinery_build_lambda", script)
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    out = mod.main()
    return Path(out or mod.DEFAULT_OUT)


# -- bootstrap --------------------------------------------------------------------------------
def bootstrap_exists(ctx: Context, account: str) -> bool:
    s3 = ctx.session.client("s3", region_name=ctx.stage_settings.region)
    try:
        s3.head_bucket(Bucket=state_bucket(account, ctx.stage_settings.region))
        return True
    except ClientError:
        return False


def bootstrap(ctx: Context, account: str) -> bool:
    """Apply infra/bootstrap once (local state in ~/.refinery/bootstrap/). True if applied."""
    if bootstrap_exists(ctx, account):
        return False
    d = bootstrap_dir(ctx, account)
    d.mkdir(parents=True, exist_ok=True)
    pv = process_vars(ctx, {"TF_DATA_DIR": str(d / ".terraform")})
    chdir = f"-chdir={infra_dir() / 'bootstrap'}"
    run(["terraform", chdir, "init", "-input=false", "-no-color"], envvars=pv)
    run(
        [
            "terraform",
            chdir,
            "apply",
            "-input=false",
            "-no-color",
            "-auto-approve",
            f"-state={d / 'terraform.tfstate'}",
            "-var",
            f"region={ctx.stage_settings.region}",
        ],
        envvars=pv,
        stream=True,
    )
    return True


# -- components -------------------------------------------------------------------------------
def declared_variables(component: str) -> set[str]:
    text = (stack_dir(component) / "variables.tf").read_text()
    return set(re.findall(r'^variable\s+"(\w+)"', text, flags=re.M))


def write_var_file(ctx: Context, component: str, values: dict[str, Any]) -> Path:
    """One generated -var-file JSON with only the variables the stack declares."""
    declared = declared_variables(component)
    data = {k: v for k, v in values.items() if k in declared and v is not None}
    p = workdir(ctx) / f"{component}.tfvars.json"
    p.write_text(json.dumps(data, indent=2, sort_keys=True))
    p.chmod(0o600)
    return p


def _cenv(ctx: Context, component: str) -> dict[str, Any]:
    return process_vars(ctx, {"TF_DATA_DIR": str(workdir(ctx) / "data" / component)})


def init(ctx: Context, component: str, account: str) -> None:
    ss = ctx.stage_settings
    (workdir(ctx) / "data" / component).mkdir(parents=True, exist_ok=True)
    run(
        [
            "terraform",
            f"-chdir={stack_dir(component)}",
            "init",
            "-reconfigure",
            "-input=false",
            "-no-color",
            f"-backend-config=bucket={state_bucket(account, ss.region)}",
            f"-backend-config=key={state_key(ctx.stage, component)}",
            f"-backend-config=region={ss.region}",
            "-backend-config=use_lockfile=true",
        ],
        envvars=_cenv(ctx, component),
    )


def summarize_plan(plan_json: dict[str, Any]) -> dict[str, Any]:
    """Counts like terraform's own line: a replace counts once as add and once as destroy."""
    add = change = destroy = 0
    destroy_types: Counter[str] = Counter()
    add_types: Counter[str] = Counter()
    for rc in plan_json.get("resource_changes", []):
        actions = rc.get("change", {}).get("actions", [])
        if "create" in actions:
            add += 1
            add_types[rc["type"]] += 1
        if "update" in actions:
            change += 1
        if "delete" in actions:
            destroy += 1
            destroy_types[rc["type"]] += 1
    return {
        "add": add,
        "change": change,
        "destroy": destroy,
        "destroy_types": dict(sorted(destroy_types.items())),
        "add_types": dict(sorted(add_types.items())),
    }


def plan(ctx: Context, component: str, var_file: Path, *, destroy: bool = False) -> dict[str, Any]:
    """terraform plan -out, then summarize `terraform show -json` of the saved plan."""
    pf = workdir(ctx) / f"{component}{'.destroy' if destroy else ''}.tfplan"
    cmd = [
        "terraform",
        f"-chdir={stack_dir(component)}",
        "plan",
        "-input=false",
        "-no-color",
        "-lock-timeout=60s",
        f"-var-file={var_file}",
        f"-out={pf}",
    ]
    if destroy:
        cmd.append("-destroy")
    pv = _cenv(ctx, component)
    run(cmd, envvars=pv, stream=True)
    shown = run(
        ["terraform", f"-chdir={stack_dir(component)}", "show", "-json", "-no-color", str(pf)],
        envvars=pv,
    )
    summary = summarize_plan(json.loads(shown.stdout or "{}"))
    summary.update(component=component, plan_file=str(pf), destroy_plan=destroy)
    return summary


def apply_plan(ctx: Context, component: str, plan_file: str | Path) -> None:
    run(
        [
            "terraform",
            f"-chdir={stack_dir(component)}",
            "apply",
            "-input=false",
            "-no-color",
            "-lock-timeout=60s",
            str(plan_file),
        ],
        envvars=_cenv(ctx, component),
        stream=True,
    )


def output(ctx: Context, component: str) -> dict[str, Any]:
    r = run(
        ["terraform", f"-chdir={stack_dir(component)}", "output", "-json", "-no-color"],
        envvars=_cenv(ctx, component),
    )
    return cast(dict[str, Any], json.loads(r.stdout or "{}"))


# -- state inspection (no terraform needed) ---------------------------------------------------
def state_info(ctx: Context, account: str, component: str) -> dict[str, Any]:
    """Is the component up? Read its state file from the state bucket."""
    s3 = ctx.session.client("s3", region_name=ctx.stage_settings.region)
    try:
        o = s3.get_object(
            Bucket=state_bucket(account, ctx.stage_settings.region),
            Key=state_key(ctx.stage, component),
        )
    except ClientError as e:
        if e.response["Error"]["Code"] in {"NoSuchKey", "NoSuchBucket", "404", "AccessDenied"}:
            return {"up": False, "resources": 0, "last_apply": None}
        raise
    state = json.loads(o["Body"].read() or b"{}")
    n = sum(len(r.get("instances", [])) for r in state.get("resources", []))
    last = o.get("LastModified")
    return {
        "up": n > 0,
        "resources": n,
        "last_apply": last.isoformat() if isinstance(last, datetime) else None,
    }


def read_state_bytes(ctx: Context, account: str, component: str) -> bytes | None:
    s3 = ctx.session.client("s3", region_name=ctx.stage_settings.region)
    try:
        return cast(
            bytes,
            s3.get_object(
                Bucket=state_bucket(account, ctx.stage_settings.region),
                Key=state_key(ctx.stage, component),
            )["Body"].read(),
        )
    except ClientError:
        return None


# -- outputs cache and the merged <stage>.json ------------------------------------------------
def _cache(ctx: Context, component: str) -> Path:
    return workdir(ctx) / f"{component}.outputs.json"


def cache_outputs(ctx: Context, component: str, outs: dict[str, Any]) -> None:
    _cache(ctx, component).write_text(json.dumps(outs))


def drop_outputs(ctx: Context, component: str) -> None:
    _cache(ctx, component).unlink(missing_ok=True)


def cached_outputs(ctx: Context, component: str) -> dict[str, Any] | None:
    p = _cache(ctx, component)
    return json.loads(p.read_text()) if p.exists() else None


def merge_outputs(ctx: Context, live: list[str]) -> Path:
    """Write ~/.refinery/<stage>.json from the cached outputs of every live component."""
    merged: dict[str, Any] = {}
    for comp in STACK_ORDER:
        if comp in live:
            merged.update(cached_outputs(ctx, comp) or {})
    p = ctx.outputs_path
    Path(ctx.config_dir).mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(merged, indent=2, sort_keys=True))
    p.chmod(0o600)
    ctx.reload()
    return p


def flat(outs: dict[str, Any]) -> dict[str, Any]:
    """terraform output -json entries to plain values."""
    return {k: (v["value"] if isinstance(v, dict) and "value" in v else v) for k, v in outs.items()}
