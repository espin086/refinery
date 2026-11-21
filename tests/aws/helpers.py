"""Shared test setup for moto: settings, buckets, table, supplier, grant."""

from __future__ import annotations

import os
from datetime import date

import boto3

from refinery.aws import keys_kms
from refinery.aws.control import Control
from refinery.config import Settings
from refinery.core.ids import new_id
from refinery.core.keys import Zone
from refinery.core.models import Grant, Run

REGION = "us-west-2"


def nid(prefix: str) -> str:
    return new_id(prefix, os.urandom(10), 1_700_000_000_000)


def fake_env(monkeypatch) -> None:
    for k, v in {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SECURITY_TOKEN": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": REGION,
        "REFINERY_STAGE": "test",
        "REFINERY_ACCOUNT_ID": "123456789012",
        "REFINERY_REGION": REGION,
        "REFINERY_NER": "none",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("REFINERY_DATA_ROLE_ARN", raising=False)


def make_settings(**kw) -> Settings:
    stage, acct = "test", "123456789012"
    buckets = {z.value: Settings.bucket_name(stage, z, acct, REGION) for z in Zone}
    base = dict(
        stage=stage,
        account_id=acct,
        region=REGION,
        table="refinery-test-control",
        buckets=buckets,
        state_machine_arn=f"arn:aws:states:{REGION}:{acct}:stateMachine:refinery-test",
        ner="none",
    )
    base.update(kw)
    return Settings(**base)


def create_infra(settings: Settings) -> None:
    s3 = boto3.client("s3", region_name=REGION)
    for b in settings.buckets.values():
        s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": REGION})
    boto3.client("dynamodb", region_name=REGION).create_table(
        TableName=settings.table,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def create_supplier(settings: Settings, control: Control, name: str = "Acme") -> str:
    sid = nid("sup")
    arn = keys_kms.create_supplier_key(sid, settings)
    _, ct = keys_kms.new_secret(arn, boto3.Session(region_name=REGION))
    control.put_supplier(sid, name, {"industry": "test"}, arn, ct)
    return sid


def add_grant(control: Control, sid: str, **kw) -> Grant:
    g = Grant(
        grant_id=nid("grt"),
        supplier_id=sid,
        uses=kw.pop("uses", ["training"]),
        starts=kw.pop("starts", date(2020, 1, 1)),
        agreement_sha256="0" * 64,
        **kw,
    )
    control.put_grant(g)
    return g


def add_run(
    control: Control, sid: str, dtype: str = "support-tickets", status: str = "created"
) -> Run:
    from datetime import UTC, datetime

    r = Run(
        run_id=nid("run"),
        supplier_id=sid,
        dataset_type=dtype,
        status=status,
        created=datetime.now(UTC),
    )
    control.put_run(r)
    return r


# ---- upload fixtures -----------------------------------------------------------------------
import gzip as _gzip  # noqa: E402
import hashlib as _hashlib  # noqa: E402
import json as _json  # noqa: E402

from refinery.aws.storage import Storage  # noqa: E402
from refinery.core.keys import object_key  # noqa: E402


def spans_for(text: str, *pairs: tuple[str, str]) -> list[dict]:
    out = []
    for value, label in pairs:
        i = text.index(value)
        out.append({"start": i, "end": i + len(value), "label": label})
    return out


def nemotron_row(uid: str, text: str, *pairs: tuple[str, str]) -> dict:
    return {
        "_source": "nemotron",
        "uid": uid,
        "text": text,
        "document_type": "memo",
        "domain": "finance",
        "spans": spans_for(text, *pairs),
    }


def gretel_row(text: str, *pairs: tuple[str, str]) -> dict:
    return {
        "_source": "gretel",
        "generated_text": text,
        "document_type": "email",
        "domain": "retail",
        "pii_spans": _json.dumps(spans_for(text, *pairs)),
    }


def bitext_row(instruction: str, response: str) -> dict:
    return {
        "_source": "bitext",
        "instruction": instruction,
        "response": response,
        "intent": "cancel_order",
        "category": "ORDER",
    }


class StubNER:
    """Finds fixed strings and reports them with a type; stands in for Comprehend."""

    name = "stub-ner"

    def __init__(self, values: dict[str, str]) -> None:
        self.values = values

    def detect(self, texts):
        from refinery.core.models import Entity

        out = []
        for t in texts:
            ents = []
            for v, typ in self.values.items():
                start = 0
                while (i := t.find(v, start)) >= 0:
                    ents.append(Entity(start=i, end=i + len(v), type=typ, detector=self.name))
                    start = i + len(v)
            out.append(ents)
        return out


def write_upload(
    settings,
    sid,
    rid,
    rows,
    name="data.jsonl",
    *,
    raw=None,
    claimed_sha=None,
    claimed_bytes=None,
    kms=None,
) -> dict:
    """Write one upload file plus manifest.json to quarantine; returns the manifest."""
    if raw is None:
        raw = "".join(_json.dumps(r) + "\n" for r in rows).encode()
        if name.endswith(".gz"):
            raw = _gzip.compress(raw)
    st = Storage(settings)
    st.put_bytes("quarantine", object_key("quarantine", sid, rid, "upload", name), raw, kms)
    manifest = {
        "files": [
            {
                "name": name,
                "bytes": len(raw) if claimed_bytes is None else claimed_bytes,
                "sha256": claimed_sha or _hashlib.sha256(raw).hexdigest(),
            }
        ]
    }
    st.put_json(
        "quarantine", object_key("quarantine", sid, rid, "upload", "manifest.json"), manifest, kms
    )
    return manifest
