"""Pre-label one clean shard with the model and write the judgments to the labeled zone."""

from __future__ import annotations

import gzip
import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

import boto3

from refinery.aws.bedrock import BedrockPreLabeler
from refinery.config import Settings
from refinery.core import ledger
from refinery.core.keys import Zone, object_key, shard_name
from refinery.core.models import Judgment, Record
from refinery.dataset_types import registry

log = logging.getLogger(__name__)
PROMPT_VERSION = 1
MAX_CHARS = 4000


def _data_session(supplier_id: str, run_id: str, settings: Settings) -> Any:
    try:
        from refinery.aws.tenant import session_for  # built by the adapter layer
    except ImportError:  # adapter not present (local runs, early builds): plain credentials
        return boto3.Session()
    return session_for(supplier_id, run_id, settings)


def label_records(
    records: list[Record],
    dt: registry.DatasetType,
    model_id: str,
    job_id: str,
    prelabeler: BedrockPreLabeler,
) -> list[Judgment]:
    texts = ["\n\n".join(dt.get_texts(r))[:MAX_CHARS] for r in records]
    results = prelabeler.label(
        texts, dt.categories, prompt_fn=dt.prelabel_prompt, parse_fn=dt.parse_model_output
    )
    now = datetime.now(UTC)
    return [
        Judgment(
            record_id=r.record_id,
            task=dt.task,
            value=value,
            source="model",
            tier="model",
            model_id=model_id,
            prompt_version=PROMPT_VERSION,
            confidence=conf,
            job_id=job_id,
            at=now,
        )
        for r, (value, conf) in zip(records, results, strict=True)
    ]


def handler(
    event: dict, context: Any = None, session: Any = None, settings: Settings | None = None
) -> dict:
    sid, rid = event["supplier_id"], event["run_id"]
    shard = int(event["shard"])
    settings = settings or Settings.from_env()
    session = session or _data_session(sid, rid, settings)
    dt = registry.get(event["dataset_type"])
    model_id = os.environ.get("REFINERY_PRELABEL_MODEL_ID") or settings.prelabel_model_id
    low_threshold = float(os.environ.get("REFINERY_LOW_CONFIDENCE", "0.7"))

    s3 = session.client("s3")
    src = object_key(Zone.CLEAN, sid, rid, "shards", shard_name(shard))
    raw = s3.get_object(Bucket=settings.bucket(Zone.CLEAN), Key=src)["Body"].read()
    records = [
        Record.model_validate_json(line)
        for line in gzip.decompress(raw).decode("utf-8").splitlines()
        if line.strip()
    ]

    # Bedrock is called with the function's own credentials: the per-supplier data role
    # carries S3/KMS/DynamoDB rights only (CONTRACTS section 6).
    labeler = BedrockPreLabeler(boto3.Session(), model_id)
    judgments = label_records(records, dt, model_id, f"pre-{rid}", labeler)

    dst = object_key(Zone.LABELED, sid, rid, "prelabel", shard_name(shard))
    s3.put_object(
        Bucket=settings.bucket(Zone.LABELED),
        Key=dst,
        Body=gzip.compress(ledger.to_lines(judgments).encode("utf-8")),
        ContentType="application/gzip",
    )
    confs = [j.confidence or 0.0 for j in judgments]
    out = {
        "shard": shard,
        "records": len(judgments),
        "mean_confidence": round(sum(confs) / len(confs), 4) if confs else 0.0,
        "low_confidence": sum(c < low_threshold for c in confs),
    }
    log.info("prelabel %s", json.dumps({"run_id": rid, **out}))  # counts only, never text
    return out
