"""Fine-tuning runs (CONTRACTS sections 16 and 20, ADR 0017).

Default backend: a SageMaker training job on managed Spot. The base model comes only from the
verified copy under `artifacts/base-models/` (channel `base`); the adapter, `evaluation.json`
and the model card are stored in `artifacts/runs/<trn>/`. `--ephemeral` brings the training
component up for the job and always takes it down afterwards.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from refinery.aws import sagemaker as sm
from refinery.aws.clients import resource
from refinery.aws.control import _from_ddb, _to_ddb
from refinery.aws.groundtruth import parse_s3_uri
from refinery.core import ids, keys
from refinery.models import security
from refinery.ops import _platform
from refinery.ops import models as ops_models
from refinery.ops.hosting import confirm_class1

TERMINAL = {"Completed", "Failed", "Stopped"}
KEEP_FROM_OUTPUT = {
    "adapter_model.safetensors": "adapter/adapter_model.safetensors",
    "adapter_config.json": "adapter/adapter_config.json",
    "evaluation.json": "evaluation.json",
    "model_card.md": "model_card.md",
}


class TrainingError(RuntimeError):
    pass


def parse_dataset(spec: str) -> tuple[str, str]:
    if "@" not in spec:
        raise TrainingError("use TYPE@VERSION, for example support-tickets@2026.12.1")
    t, v = spec.split("@", 1)
    keys.dataset_key(t, v, "manifest.json")  # validates both parts
    return t, v


def _table(ctx: Any) -> Any:
    return resource("dynamodb", ctx.settings, ctx.session).Table(ctx.settings.table)


def get_item(ctx: Any, trn_id: str) -> dict[str, Any]:
    r = _table(ctx).get_item(Key={"pk": f"TRAIN#{trn_id}", "sk": "TRAIN"}).get("Item")
    if not r:
        raise TrainingError(f"unknown training run {trn_id}")
    return dict(_from_ddb(r))


def put_item(ctx: Any, trn_id: str, **fields: Any) -> None:
    _table(ctx).put_item(
        Item=_to_ddb(
            {"pk": f"TRAIN#{trn_id}", "sk": "TRAIN", "type": "train", "trn_id": trn_id, **fields}
        )
    )


def _s3_exists(s3: Any, bucket: str, key: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except Exception:
        return False


def check_backend(backend: str, base: str) -> None:
    if backend == "sagemaker":
        return
    if backend != "fireworks":
        raise TrainingError(f"unknown backend {backend!r}")
    if base not in security.load_models().get("fireworks_trainable", []):
        raise TrainingError(
            f"{base} is not fine-tunable on Fireworks: its Gemma 4 E4B page says "
            "'Fine-tuning: Not Supported' (research note 2026-11-20). Add the base to "
            "fireworks_trainable in hosting/models.toml once Fireworks lists it, or use "
            "--backend sagemaker."
        )
    raise TrainingError("the Fireworks training backend is not implemented yet")


def finalize_outputs(
    ctx: Any, trn_id: str, job_name: str, output_uri: str, *, s3: Any = None
) -> dict[str, Any]:
    """Copy only the adapter pair, evaluation.json and model card out of model.tar.gz."""
    s3 = s3 or ctx.session.client("s3")
    bucket, key = parse_s3_uri(f"{output_uri.rstrip('/')}/{job_name}/output/model.tar.gz")
    data = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    dest_bucket = ctx.settings.bucket("artifacts")
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            target = KEEP_FROM_OUTPUT.get(Path(m.name).name)
            # Top-level files only: the tokenizer and checkpoints inside adapter/ stay behind.
            if m.isfile() and target and Path(m.name).parent.as_posix() in {".", ""}:
                f = tar.extractfile(m)
                if f is not None:
                    found[Path(m.name).name] = f.read()
    missing = set(KEEP_FROM_OUTPUT) - set(found)
    if missing:
        raise TrainingError(f"model.tar.gz is missing {sorted(missing)}")
    for name, body in found.items():
        s3.put_object(Bucket=dest_bucket, Key=f"runs/{trn_id}/{KEEP_FROM_OUTPUT[name]}", Body=body)
    return dict(json.loads(found["evaluation.json"]))


def wait_for_job(
    ctx: Any, job_name: str, *, poll_s: float, sleep: Any, timeout_s: float
) -> dict[str, Any]:
    waited = 0.0
    while True:
        d = sm.describe(ctx.session, job_name)
        if d["status"] in TERMINAL:
            return d
        if waited >= timeout_s:
            raise TrainingError(f"{job_name} still {d['status']} after {timeout_s}s")
        sleep(poll_s)
        waited += poll_s


def run(
    ctx: Any,
    dataset: str,
    *,
    base: str | None = None,
    revision: str | None = None,
    instance: str = "ml.g5.2xlarge",
    on_demand: bool = False,
    max_hours: float = 4,
    ephemeral: bool = True,
    wait: bool = True,
    backend: str = "sagemaker",
    lora_r: int = 16,
    epochs: float = 3,
    poll_s: float = 60,
    sleep: Any = time.sleep,
    s3: Any = None,
) -> dict[str, Any]:
    models = security.load_models()
    base = base or models["default"]
    entry = security.check_repo(base)
    revision = revision or entry.get("revision", "")
    check_backend(backend, base)
    security.check_revision_format(revision)
    if ephemeral and not wait:
        raise TrainingError(
            "--ephemeral takes the component down after the job, so it needs --wait"
        )
    dtype, version = parse_dataset(dataset)
    s3 = s3 or ctx.session.client("s3")
    if not _s3_exists(
        s3, ctx.settings.bucket("datasets"), keys.dataset_key(dtype, version, "manifest.json")
    ):
        raise TrainingError(f"{dataset} is not published; run `refinery dataset publish` first")
    if ops_models.get_provenance(ctx, base, revision, s3=s3) is None:
        raise TrainingError(
            f"base {base}@{revision} is not imported; run `refinery model import {base}@{revision}`"
        )
    from refinery.dataset_types import registry

    categories = ",".join(registry.get(dtype).categories)
    if ephemeral and not wait:
        raise ValueError(
            "--ephemeral needs --wait: the training component is taken down when the job ends, "
            "so the command must stay until then. Use --no-ephemeral to start and return."
        )
    trn_id = ids.new_id("trn", os.urandom(16), int(time.time() * 1000))
    job_name = f"refinery-{ctx.stage}-{trn_id.replace('_', '-').lower()}"
    started = False
    result: dict[str, Any] = {"trn_id": trn_id, "job_name": job_name, "dataset": dataset}
    try:
        if ephemeral:
            _platform.infra_up(ctx, ["training"])
            ctx.reload()
        art = ctx.settings.bucket("artifacts")
        root = f"s3://{art}/runs/{trn_id}"
        for split in ("train", "eval"):
            _platform.datasets_export(
                ctx, dtype, version, profile="default", split=split, dest=f"{root}/data/{split}/"
            )
        src_dir = Path(__file__).resolve().parents[1] / "training"
        s3.put_object(
            Bucket=art,
            Key=f"runs/{trn_id}/source/sourcedir.tar.gz",
            Body=sm.package_source(src_dir),
        )
        extra = ctx.settings.extra
        sm.start_training(
            ctx.session,
            trn_id=trn_id,
            job_name=job_name,
            image_uri=extra["training_image_uri"],
            role_arn=extra["training_role_arn"],
            instance_type=instance,
            spot=not on_demand,
            max_hours=max_hours,
            train_s3_uri=f"{root}/data/train/",
            eval_s3_uri=f"{root}/data/eval/",
            base_s3_uri=f"s3://{art}/{ops_models.model_prefix(base, revision)}",
            output_s3_uri=f"{root}/output",
            checkpoint_s3_uri=f"{root}/checkpoints/",
            source_s3_uri=f"{root}/source/sourcedir.tar.gz",
            hyperparameters={
                "base_model": base,
                "revision": revision,
                "task": "issue-category",
                "categories": categories,
                "dataset_version": dataset,
                "lora_r": lora_r,
                "epochs": epochs,
            },
            tags={"refinery:stage": ctx.stage, "refinery:run": trn_id, "refinery:dataset": dataset},
        )
        started = True
        put_item(
            ctx,
            trn_id,
            dataset=dataset,
            base=base,
            revision=revision,
            job_name=job_name,
            status="InProgress",
            spot=not on_demand,
            instance=instance,
            output_uri=f"{root}/output",
            created=datetime.now(UTC).isoformat(),
        )
        result["status"] = "InProgress"
        if not wait:
            return result
        done = wait_for_job(
            ctx, job_name, poll_s=poll_s, sleep=sleep, timeout_s=max_hours * 3600 + 7200
        )
        put_item(
            ctx,
            trn_id,
            dataset=dataset,
            base=base,
            revision=revision,
            job_name=job_name,
            status=done["status"],
            spot=not on_demand,
            instance=instance,
            output_uri=f"{root}/output",
            billable_seconds=done.get("billable_seconds"),
            training_seconds=done.get("training_seconds"),
            finished=datetime.now(UTC).isoformat(),
        )
        result.update(
            status=done["status"],
            billable_seconds=done.get("billable_seconds"),
            training_seconds=done.get("training_seconds"),
        )
        if done["status"] != "Completed":
            raise TrainingError(f"training {done['status']}: {done.get('failure_reason')}")
        result["evaluation"] = finalize_outputs(ctx, trn_id, job_name, f"{root}/output", s3=s3)
        return result
    finally:
        if started and not result.get("evaluation"):
            with contextlib.suppress(Exception):  # best effort; the reaper is the backstop
                if sm.describe(ctx.session, job_name)["status"] == "InProgress":
                    sm.stop(ctx.session, job_name)
        if ephemeral:
            confirm_class1(
                ctx,
                "infra down training (end of ephemeral run)",
                [("Component", "training"), ("Run", trn_id)],
                force_yes=True,
            )
            # Choosing --ephemeral is the consent for this teardown; never prompt at the end
            # of a long unattended job.
            prior = ctx.assume_yes
            ctx.assume_yes = True
            try:
                _platform.infra_down(ctx, ["training"], stop_running=True)
            finally:
                ctx.assume_yes = prior


def status(ctx: Any, trn_id: str) -> dict[str, Any]:
    item = get_item(ctx, trn_id)
    d = sm.describe(ctx.session, item["job_name"])
    return {**item, **{k: v for k, v in d.items() if v is not None}}


def stop(ctx: Any, trn_id: str) -> dict[str, Any]:
    item = get_item(ctx, trn_id)
    if not confirm_class1(
        ctx,
        "train stop",
        [
            ("Training run", trn_id),
            ("Job", item["job_name"]),
            ("Effect", "stops the job; checkpoints stay in S3"),
        ],
    ):
        return {"stopped": False, "trn_id": trn_id, "dry_run": ctx.dry_run}
    sm.stop(ctx.session, item["job_name"])
    return {"stopped": True, "trn_id": trn_id}


def results(ctx: Any, trn_id: str, *, s3: Any = None) -> dict[str, Any]:
    s3 = s3 or ctx.session.client("s3")
    bucket = ctx.settings.bucket("artifacts")
    ev = json.loads(
        s3.get_object(Bucket=bucket, Key=f"runs/{trn_id}/evaluation.json")["Body"].read()
    )
    card = s3.get_object(Bucket=bucket, Key=f"runs/{trn_id}/model_card.md")["Body"].read().decode()
    return {"trn_id": trn_id, "evaluation": ev, "model_card": card}
