"""Infrastructure lifecycle: bring components up and down, status, plan (CONTRACTS section 10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import boto3
import typer
from botocore.exceptions import BotoCoreError, ClientError
from rich.console import Console

from refinery.cli import safety
from refinery.ops import _guard, terraform
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

console = Console(stderr=True)
COMPONENTS = terraform.STACK_ORDER
IDLE_COST = {
    "core": "storage plus a key fee",
    "observability": "about USD 11 a month for alarms (unverified)",
    "ingestion": "nothing",
    "labeling": "nothing",
    "training": "nothing",
    "analytics": "nothing",
}
LABEL_PREFIXES = ("rf-{stage}-", "refinery-{stage}-")
TRAIN_PREFIXES = ("refinery-{stage}-", "rf-{stage}-", "trn-{stage}-")


def expand(components: list[str] | tuple[str, ...]) -> list[str]:
    """`all` expands to every component; the result is in up order."""
    names: set[str] = set()
    for c in components:
        c = c.strip().lower()
        if c == "all":
            return list(COMPONENTS)
        if c not in COMPONENTS:
            raise Refused(f"unknown component {c!r}; choose one of: all, {', '.join(COMPONENTS)}")
        names.add(c)
    if not names:
        raise Refused("name a component or `all`")
    return [c for c in COMPONENTS if c in names]


# -- values handed to each stack ---------------------------------------------------------------
def _outputs_of(ctx: Context, account: str, comps: list[str]) -> dict[str, dict[str, Any]]:
    """Plain outputs of every live component, from the cache or (cache miss) terraform."""
    out: dict[str, dict[str, Any]] = {}
    for comp in comps:
        cached = terraform.cached_outputs(ctx, comp)
        if cached is None:
            if not terraform.state_info(ctx, account, comp)["up"]:
                continue
            terraform.init(ctx, comp, account)
            cached = terraform.output(ctx, comp)
            terraform.cache_outputs(ctx, comp, cached)
        out[comp] = terraform.flat(cached)
    return out


def _live_components(ctx: Context, account: str) -> dict[str, dict[str, Any]]:
    return {c: terraform.state_info(ctx, account, c) for c in COMPONENTS}


def component_values(
    ctx: Context,
    comp: str,
    outputs: dict[str, dict[str, Any]],
    zip_path: Path | None,
    *,
    force_destroy: bool,
) -> dict[str, Any]:
    """Everything a component's -var-file may take. write_var_file keeps declared names only."""
    ss = ctx.stage_settings
    vals: dict[str, Any] = {}
    for other, outs in outputs.items():
        if other != comp:  # a stack never feeds its own outputs back (they would pin its inputs)
            vals.update(outs)
    vals.update({k: v for k, v in ss.extra.items() if v is not None})
    vals.update(stage=ctx.stage, region=ss.region)
    if zip_path is not None:
        vals["lambda_zip_path"] = str(Path(zip_path).resolve())
    if ss.prelabel_model_id:
        vals["prelabel_model_id"] = ss.prelabel_model_id
    if comp == "core":
        vals["force_destroy"] = force_destroy
    elif comp == "observability":
        vals["alert_email"] = ss.alert_email
        vals["monthly_budget_usd"] = ss.budget_usd
        ing = outputs.get("ingestion", {})
        vals["state_machine_arn"] = ing.get("state_machine_arn", "")
        vals["intake_dlq_name"] = ing.get("intake_dlq_name", "")
        vals["alarm_function_names"] = list(ing.get("function_names", []))
    elif comp == "labeling":
        vals["labeler_emails"] = list(ss.labeler_emails)
    return vals


def _check_required(ctx: Context, comp: str, vals: dict[str, Any], *, destroying: bool) -> None:
    if destroying:  # terraform wants the variables to exist, not to be meaningful
        vals.setdefault("alert_email", "")
        vals.setdefault("prelabel_model_id", "")
        return
    if comp == "observability" and not vals.get("alert_email"):
        raise Refused("observability needs --alert-email (it is remembered for the stage)")
    if comp == "ingestion" and not vals.get("prelabel_model_id"):
        raise Refused("ingestion needs --prelabel-model (a Bedrock model or inference profile id)")
    if comp != "core" and not vals.get("table"):
        raise Refused(f"{comp} needs core first: run `refinery infra up core`")


# -- running-work guard --------------------------------------------------------------------------
def _sfn_arn(ctx: Context, account: str) -> str:
    return (
        f"arn:aws:states:{ctx.stage_settings.region}:{account}:stateMachine:"
        f"refinery-{ctx.stage}-pipeline"
    )


def _running_executions(ctx: Context, account: str) -> list[dict[str, Any]]:
    sfn = ctx.session.client("stepfunctions", region_name=ctx.stage_settings.region)
    arn = _sfn_arn(ctx, account)
    try:
        pager = sfn.get_paginator("list_executions")
        pages = pager.paginate(stateMachineArn=arn, statusFilter="RUNNING")
        rows = [e for p in pages for e in p.get("executions", [])]
    except ClientError as e:
        if e.response["Error"]["Code"] in {"StateMachineDoesNotExist", "ResourceNotFound"}:
            return []
        raise
    return [{"kind": "execution", "name": e["name"], "id": e["executionArn"]} for e in rows]


def _running_sagemaker(ctx: Context, kind: str) -> list[dict[str, Any]]:
    sm = ctx.session.client("sagemaker", region_name=ctx.stage_settings.region)
    labeling = kind == "labeling-job"
    method = "list_labeling_jobs" if labeling else "list_training_jobs"
    prefixes = [p.format(stage=ctx.stage) for p in (LABEL_PREFIXES if labeling else TRAIN_PREFIXES)]
    key = "LabelingJobSummaryList" if labeling else "TrainingJobSummaries"
    name_key = "LabelingJobName" if labeling else "TrainingJobName"
    found: dict[str, dict[str, Any]] = {}
    for prefix in prefixes:
        token = None
        while True:
            kw: dict[str, Any] = {
                "StatusEquals": "InProgress",
                "NameContains": prefix,
                "MaxResults": 100,
            }
            if token:
                kw["NextToken"] = token
            r = getattr(sm, method)(**kw)
            for row in r.get(key, []):
                if row[name_key].startswith(prefix):
                    found[row[name_key]] = {
                        "kind": kind,
                        "name": row[name_key],
                        "id": row[name_key],
                    }
            token = r.get("NextToken")
            if not token:
                break
    return list(found.values())


def running_work(ctx: Context, account: str, comps: list[str]) -> list[dict[str, Any]]:
    work: list[dict[str, Any]] = []
    try:
        if "ingestion" in comps:
            work += _running_executions(ctx, account)
        if "labeling" in comps:
            work += _running_sagemaker(ctx, "labeling-job")
        if "training" in comps:
            work += _running_sagemaker(ctx, "training-job")
    except (BotoCoreError, ClientError) as e:
        raise Refused(
            f"cannot check for running work ({type(e).__name__}); refusing to take anything down"
        ) from None
    return work


def stop_work(ctx: Context, work: list[dict[str, Any]]) -> list[str]:
    stopped = []
    region = ctx.stage_settings.region
    for w in work:
        if w["kind"] == "execution":
            ctx.session.client("stepfunctions", region_name=region).stop_execution(
                executionArn=w["id"], cause="refinery infra down --stop-running"
            )
        elif w["kind"] == "labeling-job":
            ctx.session.client("sagemaker", region_name=region).stop_labeling_job(
                LabelingJobName=w["id"]
            )
        else:
            ctx.session.client("sagemaker", region_name=region).stop_training_job(
                TrainingJobName=w["id"]
            )
        stopped.append(f"{w['kind']} {w['name']}")
    return stopped


# -- data inventory and emptying (core only) -------------------------------------------------------
def _human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def data_inventory(ctx: Context) -> list[tuple[str, str]]:
    """(resource, size) for every zone bucket and the control table."""
    s = ctx.settings
    s3 = ctx.session.client("s3", region_name=s.region)
    rows: list[tuple[str, str]] = []
    for zone, bucket in sorted(s.buckets.items()):
        count = size = 0
        try:
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
                for o in page.get("Contents", []):
                    count += 1
                    size += o["Size"]
        except ClientError:
            rows.append((f"bucket {bucket}", "not readable (already gone?)"))
            continue
        rows.append((f"bucket {bucket} ({zone})", f"{count} objects, {_human(size)}"))
    try:
        table = ctx.session.resource("dynamodb", region_name=s.region).Table(s.table)
        n = 0
        kw: dict[str, Any] = {"Select": "COUNT"}
        while True:
            r = table.scan(**kw)
            n += r["Count"]
            if "LastEvaluatedKey" not in r:
                break
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]
        rows.append((f"table {s.table}", f"{n} items"))
    except ClientError:
        rows.append((f"table {s.table}", "not readable (already gone?)"))
    return rows


def empty_buckets(ctx: Context) -> dict[str, int]:
    """Delete every object version and delete marker in the zone buckets."""
    s = ctx.settings
    s3 = ctx.session.client("s3", region_name=s.region)
    removed: dict[str, int] = {}
    for bucket in s.buckets.values():
        n = 0
        try:
            for page in s3.get_paginator("list_object_versions").paginate(Bucket=bucket):
                objs = [
                    {"Key": v["Key"], "VersionId": v["VersionId"]}
                    for v in [*page.get("Versions", []), *page.get("DeleteMarkers", [])]
                ]
                for i in range(0, len(objs), 1000):
                    s3.delete_objects(
                        Bucket=bucket, Delete={"Objects": objs[i : i + 1000], "Quiet": True}
                    )
                    n += len(objs[i : i + 1000])
        except ClientError as e:
            if e.response["Error"]["Code"] != "NoSuchBucket":
                raise
        removed[bucket] = n
    return removed


def export_table(ctx: Context) -> list[dict[str, Any]]:
    s = ctx.settings
    table = ctx.session.resource("dynamodb", region_name=s.region).Table(s.table)
    items: list[dict[str, Any]] = []
    kw: dict[str, Any] = {}
    while True:
        r = table.scan(**kw)
        items.extend(r["Items"])
        if "LastEvaluatedKey" not in r:
            return items
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


# -- plans -------------------------------------------------------------------------------------
def _print_summary(summary: dict[str, Any]) -> None:
    verb = "destroy plan" if summary.get("destroy_plan") else "plan"
    console.print(
        f"[bold]{summary['component']}[/] {verb}: {summary['add']} to add, "
        f"{summary['change']} to change, {summary['destroy']} to destroy"
    )


def _prepare(
    ctx: Context,
    comp: str,
    account: str,
    outputs: dict[str, Any],
    zip_path: Any,
    *,
    destroy: bool = False,
    force_destroy: bool = False,
) -> Path:
    vals = component_values(ctx, comp, outputs, zip_path, force_destroy=force_destroy)
    _check_required(ctx, comp, vals, destroying=destroy)
    return terraform.write_var_file(ctx, comp, vals)


def _zip_for(comp: str) -> Path | None:
    root = terraform.REPO_ROOT / "build" / "lambda.zip"
    return root if comp in terraform.LAMBDA_COMPONENTS else None


def plan(ctx: Context, components: list[str]) -> dict[str, Any]:
    """Terraform plan for each component, nothing applied."""
    comps = expand(components)
    terraform.require_terraform()
    account = _guard.check_account(ctx)
    if not terraform.bootstrap_exists(ctx, account):
        raise Refused("nothing is deployed yet (no state bucket): run `refinery infra up` first")
    if any(c in terraform.LAMBDA_COMPONENTS for c in comps):
        terraform.build_lambda_zip()
    outputs = _outputs_of(ctx, account, list(COMPONENTS))
    rows = []
    for comp in comps:
        vf = _prepare(ctx, comp, account, outputs, _zip_for(comp))
        terraform.init(ctx, comp, account)
        s = terraform.plan(ctx, comp, vf)
        _print_summary(s)
        rows.append({k: s[k] for k in ("component", "add", "change", "destroy", "add_types")})
    return {"plans": rows}


# -- up ----------------------------------------------------------------------------------------
def _apply_overrides(ctx: Context, o: dict[str, Any]) -> None:
    ss = ctx.stage_settings
    if o.get("region") and o["region"] != ss.region:
        ss.region = o["region"]
        ctx.session = boto3.Session(profile_name=ss.profile, region_name=ss.region)
    if o.get("prelabel_model"):
        ss.prelabel_model_id = o["prelabel_model"]
    if o.get("alert_email"):
        ss.alert_email = o["alert_email"]
    if o.get("labeler_emails"):
        ss.labeler_emails = list(o["labeler_emails"])
    if o.get("budget") is not None:
        ss.budget_usd = float(o["budget"])


def _confirm_destroys(ctx: Context, comp: str, summary: dict[str, Any]) -> None:
    """A plan that destroys something during `up` is never applied silently."""
    if not summary["destroy"]:
        return
    types = ", ".join(f"{t} x{n}" for t, n in summary["destroy_types"].items())
    console.print(
        f"[yellow]{comp}: this plan destroys {summary['destroy']} resource(s): {types}[/]"
    )
    if _guard.interactive():
        if not typer.confirm("Apply anyway?", default=False):
            raise Refused(f"{comp}: plan with destroys declined; nothing applied")
    elif not (ctx.assume_yes and comp != "core"):
        raise Refused(
            f"{comp}: the plan destroys resources; run interactively to review it"
            + (" (core is never changed non-interactively)" if comp == "core" else "")
        )


def up(ctx: Context, components: list[str], **overrides: Any) -> dict[str, Any]:
    """Bring components up in order. Settings given here are remembered for the stage."""
    comps = expand(components)
    ss = ctx.stage_settings
    if ss.account_id and overrides.get("region") and overrides["region"] != ss.region:
        raise Refused("the region of a deployed stage cannot change")
    _apply_overrides(ctx, overrides)
    account = _guard.identity(ctx)["account"]
    safety.check_account(account, ss.account_id)
    for c in comps:  # fail early on missing inputs
        if c == "observability" and not ss.alert_email:
            raise Refused("observability needs --alert-email (it is remembered for the stage)")
        if c == "ingestion" and not ss.prelabel_model_id:
            raise Refused("ingestion needs --prelabel-model (a Bedrock model or profile id)")
    steps = [("terraform", "bootstrap state bucket (once per account and region)")]
    steps += [(c, "create or update") for c in comps]
    plan_ = _guard.make_plan(ctx, f"infra up {' '.join(comps)}", Level.RECOVERABLE, account, steps)
    if not _guard.run_guard(ctx, plan_):
        return {"dry_run": True, "components": comps}
    terraform.require_terraform()
    ss.account_id = ss.account_id or account
    ss.save(Path(ctx.config_dir))
    zip_path = (
        terraform.build_lambda_zip()
        if any(c in terraform.LAMBDA_COMPONENTS for c in comps)
        else None
    )
    terraform.bootstrap(ctx, account)
    results = []
    outputs = _outputs_of(ctx, account, list(COMPONENTS))
    try:
        for comp in comps:
            vf = _prepare(ctx, comp, account, outputs, zip_path or _zip_for(comp))
            terraform.init(ctx, comp, account)
            summary = terraform.plan(ctx, comp, vf)
            _print_summary(summary)
            _confirm_destroys(ctx, comp, summary)
            if summary["add"] or summary["change"] or summary["destroy"]:
                terraform.apply_plan(ctx, comp, summary["plan_file"])
            outs = terraform.output(ctx, comp)
            terraform.cache_outputs(ctx, comp, outs)
            outputs[comp] = terraform.flat(outs)
            results.append(
                {k: summary[k] for k in ("add", "change", "destroy")} | {"component": comp}
            )
    finally:
        live = [c for c, i in _live_components(ctx, account).items() if i["up"]]
        terraform.merge_outputs(ctx, live)
    audit_plan = _guard.make_plan(ctx, f"infra up {' '.join(comps)}", Level.RECOVERABLE, account)
    _guard.audit(ctx, audit_plan, "applied")
    return {"components": results, "outputs_file": str(ctx.outputs_path)}


# -- down --------------------------------------------------------------------------------------
def down(
    ctx: Context,
    components: list[str],
    *,
    include_data: bool = False,
    confirm: str | None = None,
    stop_running: bool = False,
) -> dict[str, Any]:
    """Destroy components in reverse order. `core` needs include_data and a class 2 confirmation."""
    comps = expand(components)
    skipped: list[str] = []
    if "core" in comps and not include_data:
        if any(c.strip().lower() == "all" for c in components):
            comps.remove("core")
            skipped.append("core (holds data; use --include-data to remove it)")
        else:
            raise Refused("core holds data and is never destroyed without --include-data")
    ss = ctx.stage_settings
    account = _guard.identity(ctx)["account"]
    safety.check_account(account, ss.account_id)
    live = {c: i for c, i in _live_components(ctx, account).items() if c in comps and i["up"]}
    if not live:
        return {"nothing_to_do": True, "skipped": skipped, "components": []}
    order = [c for c in reversed(COMPONENTS) if c in live]
    work = running_work(ctx, account, order)
    safety.check_running([f"{w['kind']} {w['name']}" for w in work], stop_running)
    terraform.require_terraform()
    outputs = _outputs_of(ctx, account, list(COMPONENTS))
    destroy_plans: dict[str, dict[str, Any]] = {}
    items: list[tuple[str, str]] = []
    for comp in order:
        vf = _prepare(
            ctx, comp, account, outputs, _zip_for(comp), destroy=True, force_destroy=comp == "core"
        )
        terraform.init(ctx, comp, account)
        s = terraform.plan(ctx, comp, vf, destroy=True)
        _print_summary(s)
        destroy_plans[comp] = s
        types = ", ".join(f"{t} x{n}" for t, n in s["destroy_types"].items()) or "no resources"
        items.append((f"destroy {comp}", f"{s['destroy']} resources: {types}"))
    data_loss = "core" in order
    data_lost = data_inventory(ctx) if data_loss else []
    plan_ = _guard.make_plan(
        ctx,
        f"infra down {' '.join(order)}" + (" --include-data" if data_loss else ""),
        Level.DATA_LOSS if data_loss else Level.RECOVERABLE,
        account,
        items,
        data_lost=data_lost,
        also_stops=[f"{w['kind']} {w['name']}" for w in work] if stop_running else [],
    )
    if not _guard.run_guard(ctx, plan_, confirm=confirm):
        return {"dry_run": True, "components": order, "plans": _brief(destroy_plans)}
    backup = None
    if data_loss:
        backup = _backup(ctx, account, order)
    _guard.audit(ctx, plan_, "started")
    stopped = stop_work(ctx, work) if stop_running else []
    done: list[str] = []
    try:
        for comp in order:
            if comp == "core":
                _destroy_core(ctx, account, outputs)
            else:
                terraform.apply_plan(ctx, comp, destroy_plans[comp]["plan_file"])
            terraform.drop_outputs(ctx, comp)
            done.append(comp)
    finally:
        still = [c for c, i in _live_components(ctx, account).items() if i["up"]]
        terraform.merge_outputs(ctx, still)
        safety.audit_local(Path(ctx.config_dir), plan_, "finished: " + ", ".join(done))
    notes = ["supplier KMS keys are separate: `refinery supplier remove` schedules them"]
    return {
        "destroyed": done,
        "skipped": skipped,
        "stopped": stopped,
        "backup": str(backup) if backup else None,
        "notes": notes,
    }


def _brief(plans: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "component": c,
            "add": p["add"],
            "change": p["change"],
            "destroy": p["destroy"],
            "destroy_types": p["destroy_types"],
        }
        for c, p in plans.items()
    ]


def _backup(ctx: Context, account: str, comps: list[str]) -> Path:
    """Control-table export and Terraform state copies, before any data is lost."""
    path = safety.backup_items(Path(ctx.config_dir), ctx.stage, export_table(ctx))
    state_dir = path.with_name(path.name.replace(".jsonl.gz", "-state"))
    state_dir.mkdir(exist_ok=True)
    for comp in comps:
        raw = terraform.read_state_bytes(ctx, account, comp)
        if raw:
            (state_dir / f"{comp}.tfstate").write_bytes(raw)
    return path


def _destroy_core(ctx: Context, account: str, outputs: dict[str, dict[str, Any]]) -> None:
    """Apply force_destroy=true first (lifts table protection), empty the buckets, destroy."""
    vf = _prepare(ctx, "core", account, outputs, None, destroy=True, force_destroy=True)
    terraform.init(ctx, "core", account)
    pre = terraform.plan(ctx, "core", vf)
    if pre["add"] or pre["change"] or pre["destroy"]:
        terraform.apply_plan(ctx, "core", pre["plan_file"])
    empty_buckets(ctx)
    final = terraform.plan(ctx, "core", vf, destroy=True)
    terraform.apply_plan(ctx, "core", final["plan_file"])


# -- status ------------------------------------------------------------------------------------
def status(ctx: Context) -> dict[str, Any]:
    ss = ctx.stage_settings
    try:
        account = _guard.identity(ctx)["account"]
    except Refused:
        account = ss.account_id
    rows = []
    for comp in COMPONENTS:
        info = (
            terraform.state_info(ctx, account, comp)
            if account
            else {"up": False, "resources": 0, "last_apply": None}
        )
        rows.append(
            {
                "component": comp,
                "state": "up" if info["up"] else "down",
                "resources": info["resources"],
                "last_apply": info["last_apply"] or "",
                "idle_cost": IDLE_COST[comp] if info["up"] else "-",
            }
        )
    return {
        "stage": ctx.stage,
        "account": account,
        "region": ss.region,
        "protected": ss.protected,
        "components": rows,
    }


def components_up(ctx: Context) -> list[str]:
    return [r["component"] for r in status(ctx)["components"] if r["state"] == "up"]
