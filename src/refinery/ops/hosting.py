"""Hosting on Fireworks (CONTRACTS section 16).

Default engine `vllm`: a Fireworks deployment running our vLLM container (`hosting/vllm.toml`)
with the official Gemma base and our LoRA adapter. Running your own vLLM container on Fireworks
is confirmed; only the request field names are provisional and live in
`hosting.fireworks.container_deployment_request`. Fallback `fireworks`: Fireworks' own engine
with the uploaded adapter. Every deployment carries a deadline in its name and is reaped.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from refinery.cli import safety
from refinery.hosting import fireworks as fw
from refinery.models import security
from refinery.ops import _platform

ENGINES = ("vllm", "fireworks")
INFERENCE_BASE = "https://api.fireworks.ai/inference/v1"


def confirm_class1(
    ctx: Any, action: str, items: list[tuple[str, str]], *, force_yes: bool = False
) -> bool:
    """Class 1 (recoverable) destructive action through the single safety gate."""
    ss = ctx.stage_settings
    plan = safety.Plan(
        action=action,
        level=safety.Level.RECOVERABLE,
        stage=ctx.stage,
        account_id=ss.account_id or "unknown",
        region=ss.region,
        profile=ss.profile,
        items=items,
    )
    ok = safety.guard(
        plan,
        protected=ss.protected,
        assume_yes=ctx.assume_yes or force_yes,
        confirm=None,
        confirm_supplier=None,
        dry_run=ctx.dry_run,
        interactive=sys.stdin.isatty(),
    )
    safety.audit_local(ctx.config_dir, plan, "approved" if ok else "not-run")
    return bool(ok)


def get_client(ctx: Any, *, opener: Any = None) -> fw.Client:
    if ctx.dry_run:
        key, acct = "dry-run-key", "dry-run-account"
    else:
        key = _platform.get_secret(ctx, "fireworks_api_key")
        acct = _platform.get_secret(ctx, "fireworks_account_id")
    kw = {"opener": opener} if opener else {}
    return fw.Client(key, acct, dry_run=ctx.dry_run, **kw)


def _artifacts(ctx: Any, s3: Any) -> tuple[Any, str]:
    return (s3 or ctx.session.client("s3")), ctx.settings.bucket("artifacts")


def fetch_adapter(ctx: Any, trn_id: str, dest: Path, *, s3: Any = None) -> dict[str, Any]:
    """Download only the two adapter files and the run's evaluation.json (for the SHA-256s)."""
    client, bucket = _artifacts(ctx, s3)
    for name in fw.ADAPTER_FILES:
        client.download_file(bucket, f"runs/{trn_id}/adapter/{name}", str(Path(dest) / name))
    body = client.get_object(Bucket=bucket, Key=f"runs/{trn_id}/evaluation.json")["Body"].read()
    return dict(json.loads(body))


def deploy(
    ctx: Any,
    trn_id: str,
    *,
    engine: str = "vllm",
    wait: bool = True,
    ttl_hours: float | None = None,
    client: fw.Client | None = None,
    s3: Any = None,
    spec: dict[str, Any] | None = None,
    sleep: Any = time.sleep,
) -> dict[str, Any]:
    if engine not in ENGINES:
        raise ValueError(f"engine must be one of {ENGINES}")
    c = client or get_client(ctx)
    spec = spec or fw.load_vllm_spec()
    ttl = ttl_hours if ttl_hours is not None else spec["deployment"]["default_ttl_hours"]
    deadline = int(time.time() + ttl * 3600)
    name = fw.display_name(trn_id, deadline)
    models = security.load_models()
    run: dict[str, Any]
    with tempfile.TemporaryDirectory(prefix="refinery-adapter-") as tmp:
        if ctx.dry_run:
            for n in fw.ADAPTER_FILES:
                (Path(tmp) / n).write_bytes(b"")
            run, base = {}, models["default"]
            adapter = _dry_adapter(tmp, c, trn_id, models)
        else:
            run = fetch_adapter(ctx, trn_id, Path(tmp), s3=s3)
            base = run["base_model"]
            fw_base = models.get("fireworks_base", {}).get(base)
            if fw_base is None:
                raise fw.FireworksError(f"no Fireworks base recorded for {base} in models.toml")
            adapter = fw.upload_adapter(c, trn_id, Path(tmp), fw_base, run.get("adapter_sha256"))
    if engine == "vllm":
        bucket = "dry-run-bucket" if ctx.dry_run else ctx.settings.bucket("artifacts")
        rev = run.get("revision", "")
        if ctx.dry_run and not spec["image"].get("digest"):  # show the shape; a real deploy refuses
            spec = {**spec, "image": {**spec["image"], "digest": "sha256:" + "0" * 64}}
        request = fw.container_deployment_request(
            deployment_id=name,
            name=name,
            adapter_model=adapter,
            spec=spec,
            base_model_dir="/models/base",
            base_model_url=f"s3://{bucket}/base-models/{base}/{rev}/",
        )
    else:
        request = fw.engine_deployment_request(
            name=name,
            adapter_model=adapter,
            base_model=models["fireworks_base"][base],
        )
    fw.create_deployment(c, name, request)
    full = f"accounts/{c.account_id}/deployments/{fw.safe_id(name)}"
    if engine == "fireworks":
        if wait:
            fw.wait_ready(c, fw.safe_id(name), sleep=sleep)
        fw.load_adapter(c, full, adapter)
    elif wait:
        fw.wait_ready(c, fw.safe_id(name), sleep=sleep)
    return {
        "deployment_id": fw.safe_id(name),
        "model": f"{adapter}#{full}",
        "engine": engine,
        "base_url": INFERENCE_BASE,
        "deadline": deadline,
        "dry_run": ctx.dry_run,
        "requests": c.sent if ctx.dry_run else None,
    }


def _dry_adapter(tmp: str, c: fw.Client, trn_id: str, models: dict[str, Any]) -> str:
    """In a dry run nothing is uploaded; show the upload requests with a placeholder id."""
    model_id = fw.safe_id(f"{trn_id}-adapter")
    base = models.get("fireworks_base", {}).get(models["default"], "accounts/fireworks/models/base")
    c.request(
        "POST",
        f"{c.account_path}/models",
        {"modelId": model_id, "baseModel": base, "files": list(fw.ADAPTER_FILES)},
    )
    return f"accounts/{c.account_id}/models/{model_id}"


def undeploy(
    ctx: Any, deployment_id: str, *, client: fw.Client | None = None, force_yes: bool = False
) -> dict[str, Any]:
    c = client or get_client(ctx)
    if not confirm_class1(
        ctx,
        "fireworks undeploy",
        [("Deployment", deployment_id), ("Effect", "deleted; billing stops, adapter stays in S3")],
        force_yes=force_yes,
    ):
        return {"deleted": False, "deployment_id": deployment_id, "dry_run": ctx.dry_run}
    fw.delete_deployment(c, deployment_id)
    return {"deleted": True, "deployment_id": deployment_id}


def list_deployments(ctx: Any, *, client: fw.Client | None = None) -> list[dict[str, Any]]:
    c = client or get_client(ctx)
    out = []
    for d in fw.list_deployments(c):
        name = d.get("displayName") or d.get("name", "")
        out.append(
            {
                "deployment_id": str(d.get("name", "")).rsplit("/", 1)[-1],
                "name": name,
                "state": d.get("state"),
                "deadline": fw.parse_deadline(name),
            }
        )
    return out


def predict(
    ctx: Any, model: str, messages: list[dict[str, Any]], *, client: fw.Client | None = None
) -> dict[str, Any]:
    return fw.chat(client or get_client(ctx), model, messages)


def reap(
    ctx: Any, *, now: float | None = None, client: fw.Client | None = None, force_yes: bool = False
) -> dict[str, Any]:
    """Delete Refinery deployments whose deadline has passed."""
    c = client or get_client(ctx)
    now = time.time() if now is None else now
    overdue = [
        d
        for d in list_deployments(ctx, client=c)
        if d["deadline"] is not None and d["deadline"] < now
    ]
    if not overdue:
        return {"deleted": [], "overdue": 0}
    if not confirm_class1(
        ctx,
        "fireworks reap",
        [("Overdue deployments", ", ".join(d["deployment_id"] for d in overdue))],
        force_yes=force_yes,
    ):
        return {"deleted": [], "overdue": len(overdue), "dry_run": ctx.dry_run}
    for d in overdue:
        fw.delete_deployment(c, d["deployment_id"])
    return {"deleted": [d["deployment_id"] for d in overdue], "overdue": len(overdue)}


def upload_model(
    ctx: Any, trn_id: str, *, client: fw.Client | None = None, s3: Any = None
) -> dict[str, Any]:
    """Send only the two adapter files to Fireworks (the `--engine fireworks` first step)."""
    c = client or get_client(ctx)
    models = security.load_models()
    with tempfile.TemporaryDirectory(prefix="refinery-adapter-") as tmp:
        if ctx.dry_run:
            return {
                "model": _dry_adapter(tmp, c, trn_id, models),
                "requests": c.sent,
                "dry_run": True,
            }
        run = fetch_adapter(ctx, trn_id, Path(tmp), s3=s3)
        base = models.get("fireworks_base", {}).get(run["base_model"])
        if base is None:
            raise fw.FireworksError(f"no Fireworks base recorded for {run['base_model']}")
        model = fw.upload_adapter(c, trn_id, Path(tmp), base, run.get("adapter_sha256"))
    return {"model": model}
