"""SageMaker Ground Truth adapter: manifest, labeling job, status, and per-worker output."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from refinery.core.models import Judgment
from refinery.dataset_types import registry

CONTENT_CLASSIFIERS = ["FreeOfPersonallyIdentifiableInformation", "FreeOfAdultContent"]
MAX_CONCURRENT_TASKS = 1000


def parse_s3_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        raise ValueError(f"not an s3 uri: {uri!r}")
    bucket, _, key = uri[5:].partition("/")
    if not bucket:
        raise ValueError(f"not an s3 uri: {uri!r}")
    return bucket, key


def build_manifest(items: list[dict[str, Any]]) -> bytes:
    """JSONL, one `{"source", "record_id"}` per item."""
    lines = [
        json.dumps({"source": it["source"], "record_id": it["record_id"]}, ensure_ascii=False)
        for it in items
    ]
    return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""


def price_parts(price_usd: float | str | Decimal) -> dict[str, int]:
    """Split a dollar price into the Dollars / Cents / TenthFractionsOfACent API fields."""
    tenths = int((Decimal(str(price_usd)) * 1000).to_integral_value(ROUND_HALF_UP))
    if tenths <= 0:
        raise ValueError("price_usd must be positive")
    return {
        "Dollars": tenths // 1000,
        "Cents": (tenths % 1000) // 10,
        "TenthFractionsOfACent": tenths % 10,
    }


def create_job(
    session: Any,
    *,
    job_name: str,
    manifest_s3_uri: str,
    output_s3_uri: str,
    template_s3_uri: str,
    role_arn: str,
    workteam_arn: str,
    pre_lambda_arn: str,
    post_lambda_arn: str,
    title: str,
    description: str,
    workers_per_item: int,
    tier: str,
    price_usd: float | str | Decimal | None = None,
    task_seconds: int = 600,
    lifetime_seconds: int = 864000,
    label_attribute: str = "issue-category",
) -> str:
    if tier not in ("private", "vendor", "public"):
        raise ValueError(f"unknown tier {tier!r}")
    input_config: dict[str, Any] = {
        "DataSource": {"S3DataSource": {"ManifestS3Uri": manifest_s3_uri}}
    }
    task: dict[str, Any] = {
        "WorkteamArn": workteam_arn,
        "UiConfig": {"UiTemplateS3Uri": template_s3_uri},
        "PreHumanTaskLambdaArn": pre_lambda_arn,
        "TaskTitle": title,
        "TaskDescription": description,
        "NumberOfHumanWorkersPerDataObject": workers_per_item,
        "TaskTimeLimitInSeconds": task_seconds,
        "TaskAvailabilityLifetimeInSeconds": lifetime_seconds,
        "MaxConcurrentTaskCount": MAX_CONCURRENT_TASKS,
        "AnnotationConsolidationConfig": {"AnnotationConsolidationLambdaArn": post_lambda_arn},
    }
    if tier == "public":
        if price_usd is None:
            raise ValueError("the public tier needs price_usd")
        task["PublicWorkforceTaskPrice"] = {"AmountInUsd": price_parts(price_usd)}
        input_config["DataAttributes"] = {"ContentClassifiers": list(CONTENT_CLASSIFIERS)}
    sm = session.client("sagemaker")
    resp = sm.create_labeling_job(
        LabelingJobName=job_name,
        LabelAttributeName=label_attribute,
        InputConfig=input_config,
        OutputConfig={"S3OutputPath": output_s3_uri},
        RoleArn=role_arn,
        HumanTaskConfig=task,
    )
    return str(resp["LabelingJobArn"])


def describe(session: Any, job_name: str) -> dict[str, Any]:
    r = session.client("sagemaker").describe_labeling_job(LabelingJobName=job_name)
    return {
        "status": r["LabelingJobStatus"],
        "counters": dict(r.get("LabelCounters", {})),
        "failure_reason": r.get("FailureReason"),
        "output": r.get("LabelingJobOutput", {}).get("OutputDatasetS3Uri"),
    }


def worker_hash(worker_id: str) -> str:
    return hashlib.sha256(worker_id.encode("utf-8")).hexdigest()[:12]


def output_manifest_uri(output_s3_uri: str, job_name: str) -> str:
    return f"{output_s3_uri.rstrip('/')}/{job_name}/manifests/output/output.manifest"


def read_output(
    session: Any, output_s3_uri: str, job_name: str, task: str, tier: str, job_id: str
) -> list[Judgment]:
    """One human Judgment per worker answer stored by the post Lambda."""
    bucket, key = parse_s3_uri(output_manifest_uri(output_s3_uri, job_name))
    body = session.client("s3").get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
    now = datetime.now(UTC)
    out: list[Judgment] = []
    for line in body.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        ann = row.get(task)
        if not isinstance(ann, dict):
            ann = next(
                (
                    v
                    for k, v in row.items()
                    if isinstance(v, dict) and "answers" in v and not k.endswith("-metadata")
                ),
                None,
            )
        if not ann:
            continue
        for a in ann.get("answers", []):
            out.append(
                Judgment(
                    record_id=row["record_id"],
                    task=task,
                    value=registry.map_gt_label(a["label"]),
                    source="human",
                    tier=tier,  # type: ignore[arg-type]
                    annotator=worker_hash(str(a["workerId"])),
                    job_id=job_id,
                    at=now,
                )
            )
    return out
