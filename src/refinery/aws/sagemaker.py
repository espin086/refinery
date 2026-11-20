"""SageMaker training adapter: package, start, describe, stop, read evaluation, find overdue."""

from __future__ import annotations

import io
import json
import tarfile
import time
from pathlib import Path
from typing import Any

from refinery.aws.groundtruth import parse_s3_uri

DEADLINE_TAG = "refinery:deadline"
DEADLINE_GRACE_SECONDS = 1800
METRICS = ("base_accuracy", "tuned_accuracy", "delta", "train_loss", "eval_loss")
VOLUME_GB = 100


def package_source(source_dir: Path) -> bytes:
    """tar.gz of the training entry point (files at the archive root, stable bytes)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.PAX_FORMAT) as tar:
        for p in sorted(Path(source_dir).rglob("*")):
            if not p.is_file() or "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            info = tar.gettarinfo(str(p), arcname=p.relative_to(source_dir).as_posix())
            info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
            with p.open("rb") as f:
                tar.addfile(info, f)
    return buf.getvalue()


def start_training(
    session: Any,
    *,
    trn_id: str,
    job_name: str,
    image_uri: str,
    role_arn: str,
    instance_type: str,
    spot: bool,
    max_hours: float,
    train_s3_uri: str,
    eval_s3_uri: str | None = None,
    base_s3_uri: str | None = None,
    output_s3_uri: str,
    checkpoint_s3_uri: str,
    source_s3_uri: str,
    hyperparameters: dict[str, Any],
    tags: dict[str, Any],
) -> str:
    max_run = int(max_hours * 3600)
    hp = {
        **hyperparameters,
        "sagemaker_program": "train.py",
        "sagemaker_submit_directory": source_s3_uri,
    }
    # `base` is the verified base-model copy (CONTRACTS section 20); train.py reads weights only
    # from it, so the job needs no Hub access for weights.
    channels = (
        [("train", train_s3_uri)]
        + ([("eval", eval_s3_uri)] if eval_s3_uri else [])
        + ([("base", base_s3_uri)] if base_s3_uri else [])
    )
    stopping: dict[str, int] = {"MaxRuntimeInSeconds": max_run}
    if spot:
        stopping["MaxWaitTimeInSeconds"] = max_run + 3600
    deadline = int(time.time()) + max_run + DEADLINE_GRACE_SECONDS
    all_tags = {"refinery:trn_id": trn_id, **{str(k): str(v) for k, v in tags.items()}}
    all_tags[DEADLINE_TAG] = str(deadline)
    resp = session.client("sagemaker").create_training_job(
        TrainingJobName=job_name,
        AlgorithmSpecification={
            "TrainingImage": image_uri,
            "TrainingInputMode": "File",
            "MetricDefinitions": [{"Name": m, "Regex": rf"{m}=([0-9\.eE+-]+);"} for m in METRICS],
        },
        RoleArn=role_arn,
        InputDataConfig=[
            {
                "ChannelName": name,
                "DataSource": {
                    "S3DataSource": {
                        "S3DataType": "S3Prefix",
                        "S3Uri": uri,
                        "S3DataDistributionType": "FullyReplicated",
                    }
                },
            }
            for name, uri in channels
        ],
        OutputDataConfig={"S3OutputPath": output_s3_uri},
        ResourceConfig={
            "InstanceType": instance_type,
            "InstanceCount": 1,
            "VolumeSizeInGB": VOLUME_GB,
        },
        StoppingCondition=stopping,
        HyperParameters={k: json.dumps(v) for k, v in hp.items()},
        EnableManagedSpotTraining=spot,
        CheckpointConfig={"S3Uri": checkpoint_s3_uri},
        EnableNetworkIsolation=False,  # PoC deviation 5: the container pulls libraries and weights
        Tags=[{"Key": k, "Value": v} for k, v in all_tags.items()],
    )
    return str(resp["TrainingJobArn"])


def describe(session: Any, job_name: str) -> dict[str, Any]:
    r = session.client("sagemaker").describe_training_job(TrainingJobName=job_name)
    return {
        "status": r["TrainingJobStatus"],
        "secondary_status": r.get("SecondaryStatus"),
        "failure_reason": r.get("FailureReason"),
        "billable_seconds": r.get("BillableTimeInSeconds"),
        "training_seconds": r.get("TrainingTimeInSeconds"),
        "metrics": {m["MetricName"]: m["Value"] for m in r.get("FinalMetricDataList", [])},
    }


def stop(session: Any, job_name: str) -> None:
    session.client("sagemaker").stop_training_job(TrainingJobName=job_name)


def read_evaluation(session: Any, output_s3_uri: str, job_name: str) -> dict[str, Any]:
    bucket, prefix = parse_s3_uri(f"{output_s3_uri.rstrip('/')}/{job_name}/output/model.tar.gz")
    data = session.client("s3").get_object(Bucket=bucket, Key=prefix)["Body"].read()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            if m.isfile() and Path(m.name).name == "evaluation.json":
                f = tar.extractfile(m)
                if f is not None:
                    return dict(json.loads(f.read()))
    raise FileNotFoundError("evaluation.json not found in model.tar.gz")


def overdue_jobs(session: Any, name_prefix: str, now: float | None = None) -> list[dict[str, Any]]:
    """InProgress jobs named `name_prefix*` whose `refinery:deadline` tag is in the past."""
    sm = session.client("sagemaker")
    now = time.time() if now is None else now
    out: list[dict[str, Any]] = []
    paginator = sm.get_paginator("list_training_jobs")
    for page in paginator.paginate(StatusEquals="InProgress", NameContains=name_prefix):
        for j in page["TrainingJobSummaries"]:
            if not j["TrainingJobName"].startswith(name_prefix):
                continue
            tags = sm.list_tags(ResourceArn=j["TrainingJobArn"]).get("Tags", [])
            raw = next((t["Value"] for t in tags if t["Key"] == DEADLINE_TAG), None)
            try:
                deadline = float(raw) if raw is not None else None
            except ValueError:
                deadline = None
            if deadline is not None and deadline < now:
                out.append(
                    {"name": j["TrainingJobName"], "arn": j["TrainingJobArn"], "deadline": deadline}
                )
    return out
