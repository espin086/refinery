from __future__ import annotations

import json
import struct

import boto3
import pytest
from moto import mock_aws

from refinery.config import Settings
from refinery.ops.context import Context, StageSettings

REGION = "us-west-2"
ACCOUNT = "123456789012"
ZONES = ("quarantine", "clean", "labeled", "datasets", "artifacts")
COMMIT = "a" * 40


def safetensors_bytes(n: int = 8) -> bytes:
    header = json.dumps({"w": {"dtype": "F32", "shape": [n // 4], "data_offsets": [0, n]}}).encode()
    return struct.pack("<Q", len(header)) + header + b"\x00" * n


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    for k, v in {
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_DEFAULT_REGION": REGION,
    }.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        sess = boto3.Session(region_name=REGION)
        buckets = {z: f"refinery-poc-{z}-{ACCOUNT}-{REGION}" for z in ZONES}
        for b in buckets.values():
            sess.client("s3").create_bucket(
                Bucket=b, CreateBucketConfiguration={"LocationConstraint": REGION}
            )
        settings = Settings(
            stage="poc",
            account_id=ACCOUNT,
            region=REGION,
            table="refinery-poc-control",
            buckets=buckets,
            extra={"training_image_uri": "img", "training_role_arn": "arn:aws:iam::1:role/r"},
        )
        yield Context(
            stage="poc",
            stage_settings=StageSettings(stage="poc", account_id=ACCOUNT, prelabel_model_id="m"),
            session=sess,
            config_dir=tmp_path,
            _settings=settings,
            assume_yes=True,
        )
