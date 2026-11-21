from __future__ import annotations

import gzip
import logging

import boto3
import pytest
from moto import mock_aws

from refinery.config import Settings
from refinery.core import ledger
from refinery.core.keys import Zone, object_key, shard_name
from refinery.core.models import Record
from refinery.handlers import prelabel
from tests.aws.labeling_helpers import REGION, set_env

SID = "sup_" + "0" * 26
RID = "run_" + "1" * 26
MARKER = "my_secret_phrase_zebra"
TEXTS = [
    f"I was double charged on my invoice {MARKER}",
    "Where is my delivery, it has not arrived",
    "hello",
]


def _rec(i: int, text: str) -> Record:
    return Record(
        record_id=f"{RID}-{i:07d}",
        dataset_type="support-tickets",
        supplier_id=SID,
        run_id=RID,
        source="upload",
        source_ref=f"row{i}",
        content={"messages": [{"role": "customer", "text": text}]},
    )


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)
    monkeypatch.setenv("REFINERY_PRELABEL_MODEL_ID", "stub")
    monkeypatch.delenv("REFINERY_LOW_CONFIDENCE", raising=False)


def _settings() -> Settings:
    buckets = {z.value: f"rf-{z.value}" for z in Zone}
    return Settings(
        stage="poc", account_id="123456789012", region=REGION, table="t", buckets=buckets
    )


@mock_aws
def test_stub_model_writes_ledger_and_logs_no_text(caplog):
    session = boto3.Session(region_name=REGION)
    s3 = session.client("s3")
    for z in ("clean", "labeled"):
        s3.create_bucket(Bucket=f"rf-{z}", CreateBucketConfiguration={"LocationConstraint": REGION})
    body = "".join(_rec(i, t).model_dump_json() + "\n" for i, t in enumerate(TEXTS))
    s3.put_object(
        Bucket="rf-clean",
        Key=object_key(Zone.CLEAN, SID, RID, "shards", shard_name(0)),
        Body=gzip.compress(body.encode()),
    )
    caplog.set_level(logging.DEBUG)
    out = prelabel.handler(
        {"supplier_id": SID, "run_id": RID, "dataset_type": "support-tickets", "shard": 0},
        None,
        session=session,
        settings=_settings(),
    )
    assert out["shard"] == 0 and out["records"] == 3
    assert out["low_confidence"] == 1  # "hello" -> other at 0.3
    assert 0 < out["mean_confidence"] < 1

    key = object_key(Zone.LABELED, SID, RID, "prelabel", shard_name(0))
    js = ledger.from_lines(
        gzip.decompress(s3.get_object(Bucket="rf-labeled", Key=key)["Body"].read()).decode()
    )
    assert len(js) == 3
    assert all(j.source == "model" and j.tier == "model" and j.job_id == f"pre-{RID}" for j in js)
    assert all(j.task == "issue-category" and j.model_id == "stub" for j in js)
    assert js[0].record_id == f"{RID}-0000000"
    assert js[0].value == "invoice"

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "prelabel" in logged
    assert MARKER not in logged and "double charged" not in logged


@mock_aws
def test_low_confidence_threshold_from_env(monkeypatch):
    monkeypatch.setenv("REFINERY_LOW_CONFIDENCE", "0.99")
    session = boto3.Session(region_name=REGION)
    s3 = session.client("s3")
    for z in ("clean", "labeled"):
        s3.create_bucket(Bucket=f"rf-{z}", CreateBucketConfiguration={"LocationConstraint": REGION})
    s3.put_object(
        Bucket="rf-clean",
        Key=object_key(Zone.CLEAN, SID, RID, "shards", shard_name(2)),
        Body=gzip.compress((_rec(0, TEXTS[0]).model_dump_json() + "\n").encode()),
    )
    out = prelabel.handler(
        {"supplier_id": SID, "run_id": RID, "dataset_type": "support-tickets", "shard": 2},
        None,
        session=session,
        settings=_settings(),
    )
    assert out["low_confidence"] == 1 and out["records"] == 1
