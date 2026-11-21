"""Build the human verification set and start its Ground Truth job (no CLI, no state writes)."""

from __future__ import annotations

import hashlib
import math
import os
import time
from collections.abc import Iterable, Sequence
from typing import Any

from refinery.aws import groundtruth
from refinery.config import Settings
from refinery.core import excerpts, sourcing
from refinery.core.ids import new_id
from refinery.core.keys import Zone, object_key
from refinery.core.models import Grant, Judgment, Record
from refinery.dataset_types.registry import DatasetType

PUBLIC_WORKERS = 3
DEFAULT_WORKERS = 1
PUBLIC_WORKTEAM_ACCOUNT = "394669845002"  # AWS-owned public workforce account; verify per region


def _hash_order(seed: int, record_id: str) -> str:
    return hashlib.sha256(f"{seed}:{record_id}".encode()).hexdigest()


def build_verification_set(
    clean_records: Sequence[Record],
    prelabels: Iterable[Judgment],
    grant: Grant,
    plugin: DatasetType,
    *,
    workforce: str = "auto",
    rule: str = "internal-first",
    records: int | None = None,
    audit_fraction: float = 0.02,
    threshold: float = 0.8,
    seed: int = 0,
    available: Iterable[str] = sourcing.TIERS,
) -> dict[str, Any]:
    """Pick records for humans: low-confidence first, then a stable random audit sample.

    Raises `sourcing.NotAllowed` when the grant forbids every requested tier.
    """
    exposure = "excerpt" if workforce == "public" else "record"
    tier = sourcing.route(grant, "low", exposure, workforce, rule, available)
    public = tier == "public"
    conf = {j.record_id: (j.confidence or 0.0) for j in prelabels if j.task == plugin.task}
    low = sorted(
        (r for r in clean_records if conf.get(r.record_id, 0.0) < threshold),
        key=lambda r: (conf.get(r.record_id, 0.0), r.record_id),
    )
    low_ids = {r.record_id for r in low}
    rest = sorted(
        (r for r in clean_records if r.record_id not in low_ids),
        key=lambda r: _hash_order(seed, r.record_id),
    )
    target = records
    if target is None:
        target = len(low) + math.ceil(audit_fraction * len(clean_records))
    items: list[dict[str, Any]] = []
    dropped = 0
    low_taken = 0
    for r in [*low, *rest]:
        if len(items) >= target:
            break
        if public:
            text = plugin.excerpt(r)
            if excerpts.has_identifiers(text):
                dropped += 1
                continue
        else:
            text = "\n\n".join(plugin.get_texts(r))
        low_taken += r.record_id in low_ids
        items.append({"record_id": r.record_id, "source": text})
    reason = f"{low_taken} below confidence {threshold}, {len(items) - low_taken} audit sample" + (
        f", {dropped} dropped for identifiers" if dropped else ""
    )
    return {"tier": tier, "items": items, "reason": reason}


def _workteam_arn(tier: str, settings: Settings) -> str:
    key = f"{tier}_workteam_arn"
    arn = settings.extra.get(key)
    if not arn and tier == "public":
        acct = PUBLIC_WORKTEAM_ACCOUNT
        arn = f"arn:aws:sagemaker:{settings.region}:{acct}:workteam/public-crowd/default"
    if not arn:
        raise sourcing.NotAllowed(f"the {tier} tier is not set up (no {key})")
    return str(arn)


def start_verification(
    session: Any,
    settings: Settings,
    supplier_id: str,
    run_id: str,
    *,
    plugin: DatasetType,
    clean_records: Sequence[Record],
    prelabels: Iterable[Judgment],
    grant: Grant,
    workforce: str = "auto",
    rule: str = "internal-first",
    records: int | None = None,
    audit_fraction: float = 0.02,
    threshold: float = 0.8,
    seed: int = 0,
    price_usd: float | str | None = None,
    workers_per_item: int | None = None,
    available: Iterable[str] = sourcing.TIERS,
) -> dict[str, Any]:
    """Write manifest + template, start the job, return the control-table `JOB#` item."""
    vset = build_verification_set(
        clean_records,
        prelabels,
        grant,
        plugin,
        workforce=workforce,
        rule=rule,
        records=records,
        audit_fraction=audit_fraction,
        threshold=threshold,
        seed=seed,
        available=available,
    )
    tier, items = vset["tier"], vset["items"]
    if not items:
        raise ValueError(f"nothing to verify: {vset['reason']}")
    workteam = _workteam_arn(tier, settings)
    if tier == "public" and price_usd is None:
        price_usd = settings.extra.get("public_price_usd")
        if price_usd is None:
            raise ValueError(
                "the public tier needs price_usd (or public_price_usd in the settings)"
            )
    extra = settings.extra
    job_id = new_id("job", os.urandom(10), int(time.time() * 1000))
    job_name = f"rf-{settings.stage}-{job_id.replace('_', '-')}"[:63]
    bucket = settings.bucket(Zone.LABELED)
    base = object_key(Zone.LABELED, supplier_id, run_id, "gt", job_id)
    s3 = session.client("s3")
    s3.put_object(
        Bucket=bucket, Key=f"{base}/manifest.jsonl", Body=groundtruth.build_manifest(items)
    )
    s3.put_object(
        Bucket=bucket,
        Key=f"{base}/template.liquid.html",
        Body=plugin.gt_template(plugin.categories).encode("utf-8"),
    )
    output_uri = f"s3://{bucket}/{base}/output"
    arn = groundtruth.create_job(
        session,
        job_name=job_name,
        manifest_s3_uri=f"s3://{bucket}/{base}/manifest.jsonl",
        output_s3_uri=output_uri,
        template_s3_uri=f"s3://{bucket}/{base}/template.liquid.html",
        role_arn=extra["labeling_role_arn"],
        workteam_arn=workteam,
        pre_lambda_arn=extra["gt_pre_lambda_arn"],
        post_lambda_arn=extra["gt_post_lambda_arn"],
        title=f"Check the {plugin.task.replace('-', ' ')}",
        description="Pick the category that best fits each short text.",
        workers_per_item=workers_per_item
        or (PUBLIC_WORKERS if tier == "public" else DEFAULT_WORKERS),
        tier=tier,
        price_usd=price_usd,
        label_attribute=plugin.task,
    )
    return {
        "job_id": job_id,
        "job_name": job_name,
        "labeling_job_arn": arn,
        "tier": tier,
        "task": plugin.task,
        "status": "InProgress",
        "records": len(items),
        "s3_output": output_uri,
        "reason": vset["reason"],
    }
