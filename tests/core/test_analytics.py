"""Known answers for the analytics catalog rules (spec `analytics`, change 0003)."""

import json
from pathlib import Path

from refinery.core import analytics as a

SUP = "sup_" + "0" * 26
RUN = "run_" + "1" * 26
TABLES = json.loads(
    (Path(__file__).resolve().parents[2] / "infra/stacks/analytics/tables.json").read_text()
)


def test_database_name_has_no_hyphen():
    assert a.database_name("poc") == "refinery_poc"
    assert a.database_name("my-test") == "refinery_my_test"


def test_scenario_new_ledger_batch_becomes_a_partition():
    """Scenario: New ledger batch."""
    keys = [
        f"{SUP}/{RUN}/prelabel/00000.jsonl.gz",
        f"{SUP}/{RUN}/prelabel/00001.jsonl.gz",
        f"{SUP}/{RUN}/judgments/job_A/part-00000.jsonl.gz",
    ]
    assert a.ledger_partitions(keys) == [
        a.Partition((SUP, RUN, "job_A"), f"{SUP}/{RUN}/judgments/job_A/"),
        a.Partition((SUP, RUN, "prelabel"), f"{SUP}/{RUN}/prelabel/"),
    ]


def test_scenario_other_objects_never_become_partitions():
    """Scenario: Other objects never become partitions (labeled records and task files)."""
    keys = [
        f"{SUP}/{RUN}/final/00000.jsonl.gz",  # labeled records, carry text
        f"{SUP}/{RUN}/gt/job_A/manifest.jsonl",
        f"{SUP}/{RUN}/judgments/part-00000.jsonl.gz",  # no job folder
        f"not-a-supplier/{RUN}/prelabel/00000.jsonl.gz",
        "access-logs/2026-11-21",
    ]
    assert a.ledger_partitions(keys) == []


def test_dataset_partitions_need_a_shard():
    keys = [
        "support-tickets/2026.12.1/shards/part-00000.jsonl.gz",
        "support-tickets/2026.12.1/shards/part-00001.jsonl.gz",
        "support-tickets/2026.12.1/manifest.json",
        "support-tickets/2026.12.2/manifest.json",  # no shards yet
        "Bad_Type/2026.12.1/shards/part-00000.jsonl.gz",
    ]
    assert a.dataset_partitions(keys) == [
        a.Partition(("support-tickets", "2026.12.1"), "support-tickets/2026.12.1/shards/")
    ]


ITEMS = [
    {
        "pk": f"SUP#{SUP}",
        "sk": "PROFILE",
        "type": "supplier",
        "name": "Acme",
        "created": "2026-11-20T00:00:00+00:00",
        "kms_key_arn": "arn:aws:kms:us-west-2:1:key/k",
        "secret_ct": "Q0lQSEVSVEVYVA==",
        "profile": {"industry": "retail"},
    },
    {
        "pk": f"SUP#{SUP}",
        "sk": "GRANT#grt_x",
        "type": "grant",
        "grant_id": "grt_x",
        "supplier_id": SUP,
        "uses": ["training"],
        "starts": "2026-01-01",
        "ends": None,
        "agreement_sha256": "abc",
        "labeling_tiers": ["private"],
        "pooling": False,
        "revoked": False,
    },
    {
        "pk": f"SUP#{SUP}",
        "sk": f"RUN#{RUN}",
        "type": "run",
        "run_id": RUN,
        "supplier_id": SUP,
        "dataset_type": "support-tickets",
        "status": "held",
        "created": "2026-11-20T01:00:00+00:00",
        "source": "upload",
        "stats": {"records": 5882, "chars": 1200000, "shards": 3, "held_reason": "recall-or-leak"},
    },
    {
        "pk": f"SUP#{SUP}",
        "sk": "AUDIT#2026-11-20T01:00:00+00:00#evt_1",
        "type": "audit",
        "event_id": "evt_1",
        "at": "2026-11-20T01:00:00+00:00",
        "action": "run.held",
        "actor": "pipeline",
        "detail": {"recall": 0.97},
    },
    {
        "pk": f"SUP#{SUP}",
        "sk": "JOB#job_A",
        "type": "job",
        "job_id": "job_A",
        "run_id": RUN,
        "tier": "private",
        "task": "issue-category",
        "status": "Completed",
        "records": 120,
        "consolidated": True,
        "created": "2026-11-20T02:00:00+00:00",
        "agreement": {"private": 0.93},
    },
    {
        "pk": f"SUP#{SUP}",
        "sk": f"APPROVAL#{RUN}",
        "type": "approval",
        "approved_by": "Dana",
        "sha256": "f00",
        "at": "2026-11-20T03:00:00+00:00",
    },
    {
        "pk": "TRAIN#trn_1",
        "sk": "TRAIN",
        "type": "train",
        "trn_id": "trn_1",
        "dataset": "support-tickets@2026.12.1",
        "instance": "ml.g5.2xlarge",
        "spot": True,
        "status": "Completed",
        "billable_seconds": 900,
        "training_seconds": 2400,
        "job_name": "refinery-test-trn-1",
    },
    {
        "pk": "TOKEN#deadbeef",
        "sk": "TOKEN",
        "type": "token",
        "supplier_id": SUP,
        "uses_left": 1,
    },
    {"pk": f"RUN#{RUN}", "sk": "RUN", "type": "run-pointer", "supplier_id": SUP},
]
AT = "2026-11-21T00:00:00+00:00"


def test_snapshot_rows_known_answer():
    rows = a.snapshot_rows(ITEMS, AT)
    assert {t: len(r) for t, r in rows.items()} == {
        "suppliers": 1,
        "grants": 1,
        "runs": 1,
        "audit_events": 1,
        "labeling_jobs": 1,
        "approvals": 1,
        "training_runs": 1,
    }
    run = rows["runs"][0]
    assert (run["run_id"], run["supplier_id"], run["status"]) == (RUN, SUP, "held")
    assert (run["records"], run["chars"], run["shards"]) == (5882, 1200000, 3)
    assert json.loads(run["stats_json"])["held_reason"] == "recall-or-leak"
    assert rows["audit_events"][0]["detail_json"] == '{"recall":0.97}'
    assert rows["approvals"][0]["run_id"] == RUN
    assert rows["training_runs"][0]["billable_seconds"] == 900
    assert json.loads(rows["labeling_jobs"][0]["detail_json"])["agreement"] == {"private": 0.93}
    assert all(r["snapshot_at"] == AT for t in rows.values() for r in t)


def test_scenario_supplier_secrets_are_not_copied():
    """Scenario: Supplier secrets are not copied."""
    text = json.dumps(a.snapshot_rows(ITEMS, AT))
    for secret in ("secret_ct", "Q0lQSEVSVEVYVA==", "kms_key_arn", "agreement_sha256"):
        assert secret not in text
    assert set(a.snapshot_rows(ITEMS, AT)["suppliers"][0]) == {
        "supplier_id",
        "name",
        "created",
        "snapshot_at",
    }


def test_scenario_tokens_are_not_copied():
    """Scenario: Tokens are not copied."""
    text = json.dumps(a.snapshot_rows(ITEMS, AT))
    assert "deadbeef" not in text and "uses_left" not in text and "run-pointer" not in text


def test_version_row_known_answer():
    manifest = {
        "dataset_type": "support-tickets",
        "version": "2026.12.1",
        "created": "2026-11-20T04:00:00+00:00",
        "label_tier": "private",
        "records": 300,
        "shards": [
            {"name": "part-00000.jsonl.gz", "sha256": "a", "bytes": 1000, "records": 200},
            {"name": "part-00001.jsonl.gz", "sha256": "b", "bytes": 500, "records": 100},
        ],
        "suppliers": [SUP],
        "pooled": False,
    }
    card = {"recall": {"overall": 0.995, "threshold": 0.99}, "duplicate_rate": 0.01}
    row = a.version_row(manifest, card, AT)
    assert (row["records"], row["shards"], row["bytes"]) == (300, 2, 1500)
    assert (row["recall_overall"], row["duplicate_rate"]) == (0.995, 0.01)
    assert row["suppliers"] == [SUP] and row["pooled"] is False
    assert a.version_row(manifest, None, AT)["recall_overall"] is None


def test_scenario_rows_match_catalog_columns():
    """Scenario: Rows match catalog columns (one schema file for Terraform and the package)."""
    rows = a.snapshot_rows(ITEMS, AT)
    rows["dataset_versions"] = [a.version_row({"shards": []}, None, AT)]
    assert set(rows) == set(a.SNAPSHOT_TABLES)
    for table, got in rows.items():
        cols = [c[0] for c in TABLES[table]["columns"]]
        assert list(got[0]) == cols, table
        assert TABLES[table]["prefix"] == f"{a.SNAPSHOT_PREFIX}/{table}/"
        assert a.snapshot_key(table).startswith(TABLES[table]["prefix"])
    assert [p[0] for p in TABLES[a.LEDGER_TABLE]["partitions"]] == [
        "supplier_id",
        "run_id",
        "batch",
    ]
    assert [p[0] for p in TABLES[a.RECORDS_TABLE]["partitions"]] == ["dataset_type", "version"]


def test_ledger_columns_are_the_judgment_fields():
    from refinery.core.models import Judgment

    assert [c[0] for c in TABLES["ledger"]["columns"]] == list(Judgment.model_fields)


def test_to_jsonl_is_one_compact_object_per_line():
    assert a.to_jsonl([{"b": 1, "a": None}, {"a": [1]}]) == '{"a":null,"b":1}\n{"a":[1]}\n'
    assert a.to_jsonl([]) == ""


def test_scan_cost_bills_at_least_ten_megabytes():
    assert a.scan_cost_usd(0) == 0.0
    assert a.scan_cost_usd(1) == a.scan_cost_usd(10 * 1024**2)  # 10 MB minimum
    assert a.scan_cost_usd(1024**4) == 5.0  # one terabyte at USD 5
    assert round(a.scan_cost_usd(1024**3), 6) == 0.004883  # the default 1 GB limit
