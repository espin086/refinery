"""`refinery doctor`: what is ready, what is missing, what only a real call can confirm."""

from __future__ import annotations

import re
import sys
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from refinery.ops import _guard, secrets, terraform
from refinery.ops._guard import Refused
from refinery.ops.context import Context

OK, MISSING, CONFIRM = "ok", "missing", "to confirm"
QUOTAS = (
    ("sagemaker", "ml.g5.2xlarge for spot training job usage", 1),
    ("sagemaker", "ml.g5.2xlarge for training job usage", 1),
    ("lambda", "Concurrent executions", 1000),
)


def _quota_values(ctx: Context, service: str) -> dict[str, float]:
    sq = ctx.session.client("service-quotas", region_name=ctx.stage_settings.region)
    out: dict[str, float] = {}
    token = None
    while True:
        kw: dict[str, Any] = {"ServiceCode": service, "MaxResults": 100}
        if token:
            kw["NextToken"] = token
        r = sq.list_service_quotas(**kw)
        for q in r.get("Quotas", []):
            out[q["QuotaName"].lower()] = q.get("Value", 0)
        token = r.get("NextToken")
        if not token:
            return out


def _aws_cli_version() -> str:
    r = terraform.run(["aws", "--version"])
    text = f"{r.stdout or ''} {r.stderr or ''}"
    m = re.search(r"aws-cli/(\d+)\.(\d+)", text)
    if not m:
        raise Refused("cannot read the AWS CLI version")
    return m.group(0).removeprefix("aws-cli/")


def run(ctx: Context, prelabel_model: str | None = None) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, status: str, detail: str = "") -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    v = sys.version_info
    add("Python >= 3.12", OK if v >= (3, 12) else MISSING, f"{v.major}.{v.minor}.{v.micro}")

    try:
        tv = terraform.terraform_version()
        have = ".".join(map(str, tv))
        add("Terraform >= 1.10", OK if tv >= terraform.MIN_TERRAFORM else MISSING, have)
    except (Refused, RuntimeError) as e:
        add("Terraform >= 1.10", MISSING, str(e).splitlines()[0])

    try:
        ver = _aws_cli_version()
        add("AWS CLI v2", OK if ver.startswith("2.") else MISSING, ver)
    except (Refused, RuntimeError) as e:
        add("AWS CLI v2", MISSING, str(e).splitlines()[0])

    identity = None
    try:
        identity = _guard.identity(ctx)
        recorded = ctx.stage_settings.account_id
        if recorded and recorded != identity["account"]:
            add(
                "AWS identity",
                MISSING,
                f"{identity['arn']} is in {identity['account']}, "
                f"but stage {ctx.stage} is in {recorded}",
            )
        else:
            add("AWS identity", OK, f"{identity['arn']} (account {identity['account']})")
    except Refused as e:
        add("AWS identity", MISSING, str(e))
    add("Region", OK if ctx.stage_settings.region else MISSING, ctx.stage_settings.region)

    model = prelabel_model or ctx.stage_settings.prelabel_model_id
    if not model:
        add("Bedrock access", CONFIRM, "no pre-label model given (--prelabel-model)")
    elif identity is None:
        add("Bedrock access", CONFIRM, "needs an AWS identity")
    else:
        try:
            ctx.session.client("bedrock-runtime", region_name=ctx.stage_settings.region).converse(
                modelId=model,
                messages=[{"role": "user", "content": [{"text": "ok"}]}],
                inferenceConfig={"maxTokens": 1, "temperature": 0},
            )
            add("Bedrock access", OK, f"1-token call to {model} worked")
        except (ClientError, BotoCoreError) as e:
            add("Bedrock access", MISSING, f"{type(e).__name__}: {model}; see runbook 00 step 3")

    for service, name, want in QUOTAS:
        label = f"Quota: {name}"
        if identity is None:
            add(label, CONFIRM, "needs an AWS identity")
            continue
        try:
            vals = _quota_values(ctx, service)
        except (ClientError, BotoCoreError) as e:
            add(label, CONFIRM, f"could not list quotas ({type(e).__name__})")
            continue
        key = name.lower()
        val = vals.get(key)
        if val is None:
            val = next((x for k, x in vals.items() if key in k), None)
        if val is None:
            add(label, CONFIRM, "quota not found by name; check Service Quotas")
        elif val >= want:
            add(label, OK, f"{val:g}")
        elif val > 0:
            add(label, CONFIRM, f"{val:g}; runbook 00 asks for {want:g}")
        else:
            add(label, MISSING, f"{val:g}; request it (runbook 00 step 4)")

    if identity is None:
        add("Secrets", CONFIRM, "needs an AWS identity")
    else:
        try:
            have_secrets = {r["name"] for r in secrets.list_secrets(ctx)["secrets"]}
            for n in secrets.KNOWN:
                add(
                    f"Secret: {n}",
                    OK if n in have_secrets else CONFIRM,
                    "present" if n in have_secrets else "not set",
                )
        except (ClientError, BotoCoreError) as e:
            add("Secrets", CONFIRM, f"could not list ({type(e).__name__})")

    if identity is None:
        add("Deployed components", CONFIRM, "needs an AWS identity")
    else:
        from refinery.ops import infra

        try:
            up = infra.components_up(ctx)
            add("Deployed components", OK if "core" in up else CONFIRM, ", ".join(up) or "none up")
        except (ClientError, BotoCoreError, Refused) as e:
            add("Deployed components", CONFIRM, str(e))

    return {"stage": ctx.stage, "ok": all(c["status"] != MISSING for c in checks), "checks": checks}
