"""`refinery analytics`: sync against moto S3 and DynamoDB with a fake catalog and Athena."""

from __future__ import annotations

import dataclasses
import gzip
import json

import boto3
import pytest

from refinery.aws.storage import Storage
from refinery.core import analytics as core
from refinery.core.keys import Zone, dataset_key, object_key
from refinery.ops import analytics
from refinery.ops._guard import Refused
from tests.aws import helpers as h
from tests.ops import helpers as oh

DB, WG = "refinery_test", "refinery-test"


class FakeGlue:
    """The four catalog calls sync makes."""

    def __init__(self) -> None:
        self.partitions: dict[str, dict[tuple[str, ...], str]] = {}
        self.batches = 0

    def get_paginator(self, name):
        assert name == "get_partitions"
        fake = self

        class Pager:
            def paginate(self, DatabaseName, TableName):  # noqa: N803
                assert DatabaseName == DB
                have = fake.partitions.get(TableName, {})
                return [{"Partitions": [{"Values": list(v)} for v in have]}]

        return Pager()

    def get_table(self, DatabaseName, Name):  # noqa: N803
        return {"Table": {"StorageDescriptor": {"Location": "s3://placeholder/", "Columns": []}}}

    def batch_create_partition(self, DatabaseName, TableName, PartitionInputList):  # noqa: N803
        assert len(PartitionInputList) <= 100
        self.batches += 1
        for p in PartitionInputList:
            self.partitions.setdefault(TableName, {})[tuple(p["Values"])] = p["StorageDescriptor"][
                "Location"
            ]
        return {}


class FakeAthena:
    def __init__(self, state="SUCCEEDED", pending=1) -> None:
        self.state, self.pending = state, pending
        self.started: list[dict] = []
        self.saved = [
            {"Name": "pipeline-status", "Description": "Runs by status.", "QueryString": "SELECT 1"}
        ]

    def list_named_queries(self, WorkGroup, **kw):  # noqa: N803
        assert WorkGroup == WG
        return {"NamedQueryIds": ["q1"]}

    def batch_get_named_query(self, NamedQueryIds):  # noqa: N803
        return {"NamedQueries": self.saved}

    def start_query_execution(self, **kw):
        self.started.append(kw)
        return {"QueryExecutionId": "qid-1"}

    def get_query_execution(self, QueryExecutionId):  # noqa: N803
        if self.pending > 0:
            self.pending -= 1
            return {"QueryExecution": {"Status": {"State": "RUNNING"}}}
        status = {"State": self.state}
        if self.state == "FAILED":
            status["StateChangeReason"] = "Bytes scanned limit was exceeded"
        return {"QueryExecution": {"Status": status, "Statistics": {"DataScannedInBytes": 2048}}}

    def get_query_results(self, QueryExecutionId, MaxResults):  # noqa: N803
        def row(*v):
            return {"Data": [{"VarCharValue": x} if x is not None else {} for x in v]}

        return {
            "ResultSet": {
                "ResultSetMetadata": {"ColumnInfo": [{"Name": "status"}, {"Name": "runs"}]},
                "Rows": [row("status", "runs"), row("held", "1"), row("published", None)],
            }
        }


@pytest.fixture
def actx(env, tmp_path):
    settings = dataclasses.replace(env, extra={"analytics_database": DB, "analytics_workgroup": WG})
    return oh.make_ctx(tmp_path, settings)


def _seed(env):
    ctl, sid, _ = oh.make_supplier_with_grant(env)
    rid = h.add_run(ctl, sid, status="prelabeled").run_id
    recs = [oh.ticket(sid, rid, i) for i in range(4)]
    oh.seed_prelabels(env, sid, rid, recs)
    st = Storage(env)
    blob = gzip.compress(b'{"record_id":"x"}\n')
    st.put_bytes(
        Zone.LABELED,
        object_key(Zone.LABELED, sid, rid, "judgments", "job_A", "part-00000.jsonl.gz"),
        blob,
    )
    st.put_bytes(Zone.LABELED, object_key(Zone.LABELED, sid, rid, "final", "00000.jsonl.gz"), blob)
    st.put_bytes(
        Zone.DATASETS,
        dataset_key("support-tickets", "2026.12.1", "shards", "part-00000.jsonl.gz"),
        blob,
    )
    st.put_json(
        Zone.DATASETS,
        dataset_key("support-tickets", "2026.12.1", "manifest.json"),
        {
            "dataset_type": "support-tickets",
            "version": "2026.12.1",
            "records": 4,
            "shards": [{"name": "part-00000.jsonl.gz", "bytes": 10, "records": 4}],
            "suppliers": [sid],
            "pooled": False,
        },
    )
    ctl.audit(sid, "run.created", "tester", {"run_id": rid})
    return sid, rid


def _snapshot(env, table):
    body = (
        boto3.client("s3", region_name=h.REGION)
        .get_object(Bucket=env.bucket(Zone.ARTIFACTS), Key=core.snapshot_key(table))["Body"]
        .read()
    )
    return [json.loads(line) for line in gzip.decompress(body).decode().splitlines()]


def test_scenario_new_ledger_batch_and_second_sync_adds_nothing(actx, env):
    """Scenarios: New ledger batch; Second sync adds nothing."""
    sid, rid = _seed(env)
    glue = FakeGlue()
    first = analytics.sync(actx, glue=glue)
    assert first["ledger_partitions_added"] == 2 and first["dataset_partitions_added"] == 1
    labeled, datasets = env.bucket(Zone.LABELED), env.bucket(Zone.DATASETS)
    assert glue.partitions["ledger"] == {
        (sid, rid, "prelabel"): f"s3://{labeled}/{sid}/{rid}/prelabel/",
        (sid, rid, "job_A"): f"s3://{labeled}/{sid}/{rid}/judgments/job_A/",
    }
    assert glue.partitions["dataset_records"] == {
        ("support-tickets", "2026.12.1"): f"s3://{datasets}/support-tickets/2026.12.1/shards/"
    }
    batches = glue.batches
    second = analytics.sync(actx, glue=glue)
    assert second["ledger_partitions_added"] == 0 and second["dataset_partitions_added"] == 0
    assert second["ledger_partitions"] == 2 and glue.batches == batches


def test_scenario_other_objects_never_become_partitions(actx, env):
    """Scenario: Other objects never become partitions (`final/` holds record text)."""
    _seed(env)
    glue = FakeGlue()
    analytics.sync(actx, glue=glue)
    assert not any("/final/" in loc for loc in glue.partitions["ledger"].values())


def test_sync_writes_the_control_snapshot_without_secrets(actx, env):
    """Scenarios: Supplier secrets are not copied; Tokens are not copied."""
    sid, rid = _seed(env)
    from refinery.aws.control import Control

    Control(env).create_token("upload", sid, rid, 2_000_000_000, 1, 10)
    out = analytics.sync(actx, glue=FakeGlue())
    assert out["snapshot_rows"]["suppliers"] == 1 and out["snapshot_rows"]["dataset_versions"] == 1
    assert _snapshot(env, "suppliers") == [
        {
            "supplier_id": sid,
            "name": "Acme",
            "created": _snapshot(env, "suppliers")[0]["created"],
            "snapshot_at": out["snapshot_at"],
        }
    ]
    assert _snapshot(env, "audit_events")[0]["action"] == "run.created"
    assert _snapshot(env, "dataset_versions")[0]["bytes"] == 10
    s3 = boto3.client("s3", region_name=h.REGION)
    everything = b"".join(
        gzip.decompress(
            s3.get_object(Bucket=env.bucket(Zone.ARTIFACTS), Key=core.snapshot_key(t))[
                "Body"
            ].read()
        )
        for t in core.SNAPSHOT_TABLES
    )
    assert b"secret_ct" not in everything and b"uses_left" not in everything


def test_sync_registers_more_than_one_batch_of_partitions():
    glue = FakeGlue()
    parts = [core.Partition((f"t{i}", "2026.12.1"), f"t{i}/2026.12.1/shards/") for i in range(250)]
    assert analytics._register(glue, DB, "dataset_records", "b", parts) == 250
    assert glue.batches == 3


def test_not_deployed_is_refused(ctx):
    with pytest.raises(Refused, match="infra up analytics"):
        analytics.sync(ctx, glue=FakeGlue())


def test_queries_lists_saved_queries(actx):
    out = analytics.queries(actx, athena=FakeAthena())
    assert out["workgroup"] == WG
    assert [q["name"] for q in out["queries"]] == ["pipeline-status"]


def test_scenario_saved_query_by_name(actx):
    """Scenario: Saved query by name."""
    athena = FakeAthena()
    out = analytics.query(actx, name="pipeline-status", athena=athena, sleep=lambda s: None)
    assert athena.started == [
        {"QueryString": "SELECT 1", "WorkGroup": WG, "QueryExecutionContext": {"Database": DB}}
    ]
    assert out["state"] == "SUCCEEDED" and out["scanned_bytes"] == 2048
    assert out["estimated_cost_usd"] == round(core.scan_cost_usd(2048), 6) > 0
    assert out["rows"] == [{"status": "held", "runs": "1"}, {"status": "published", "runs": None}]
    assert out["truncated"] is False


def test_scenario_cancelled_query_reports_the_reason(actx):
    """Scenario: Runaway query is cancelled (the CLI reports why and exits non-zero)."""
    out = analytics.query(
        actx, sql="SELECT * FROM ledger", athena=FakeAthena("FAILED"), sleep=lambda s: None
    )
    assert out["ok"] is False and "limit was exceeded" in out["reason"] and "rows" not in out


def test_query_argument_and_name_checks(actx):
    with pytest.raises(Refused, match="exactly one"):
        analytics.query(actx, athena=FakeAthena())
    with pytest.raises(Refused, match="exactly one"):
        analytics.query(actx, sql="SELECT 1", name="x", athena=FakeAthena())
    with pytest.raises(Refused, match="no saved query 'nope'"):
        analytics.query(actx, name="nope", athena=FakeAthena())


def test_query_times_out(actx):
    with pytest.raises(TimeoutError, match="still RUNNING"):
        analytics.query(
            actx, sql="SELECT 1", timeout_s=2, athena=FakeAthena(pending=99), sleep=lambda s: None
        )
