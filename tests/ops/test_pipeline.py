# ruff: noqa: E501, RUF059
"""Runs, labeling, review, publish, share and export over moto, with Ground Truth faked."""

import gzip
import json
from dataclasses import replace
from datetime import UTC, datetime

import boto3
import pytest

from refinery.aws import groundtruth
from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.cli.safety import Refused
from refinery.core.keys import Zone, dataset_key, object_key
from refinery.core.models import Judgment
from refinery.handlers import link_broker
from refinery.ops import buyers, datasets, labeling, review, runs
from tests.aws import helpers as h
from tests.ops import helpers as oh

TASK = "issue-category"
EXTRA = {
    "private_workteam_arn": "arn:aws:sagemaker:us-west-2:123456789012:workteam/private/x",
    "labeling_role_arn": "arn:aws:iam::123456789012:role/labeling",
    "gt_pre_lambda_arn": "arn:aws:lambda:us-west-2:123456789012:function:pre",
    "gt_post_lambda_arn": "arn:aws:lambda:us-west-2:123456789012:function:post",
    "link_broker_url": "https://broker.example.test/",
}


@pytest.fixture
def pctx(env, tmp_path, monkeypatch):
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    settings = replace(env, extra=EXTRA)
    return oh.make_ctx(tmp_path, settings, assume_yes=False)


@pytest.fixture
def gt(monkeypatch):
    """Fake Ground Truth: records created jobs; `state` drives describe and the output."""
    box = {"jobs": [], "status": "InProgress", "judgments": []}

    def create_job(session, **kw):
        box["jobs"].append(kw)
        return f"arn:aws:sagemaker:us-west-2:123456789012:labeling-job/{kw['job_name']}"

    monkeypatch.setattr(groundtruth, "create_job", create_job)
    monkeypatch.setattr(
        groundtruth, "describe",
        lambda session, name: {"status": box["status"], "counters": {"HumanLabeled": 3},
                               "failure_reason": None, "output": None},
    )  # fmt: skip
    monkeypatch.setattr(
        groundtruth, "read_output", lambda session, uri, name, task, tier, job_id: box["judgments"]
    )
    return box


def prelabeled_run(pctx, n=150, wrong_every=15, **grant):
    """A supplier with a grant and a prelabeled run holding `n` cleaned records."""
    s = pctx.settings
    ctl, sid, g = oh.make_supplier_with_grant(s, **grant)
    run = h.add_run(ctl, sid, status="prelabeled")
    recs = oh.seed_clean(s, sid, run.run_id, n)
    oh.seed_prelabels(s, sid, run.run_id, recs, wrong_every=wrong_every)
    ctl.update_run(sid, run.run_id, stats={"records": n, "shards": 2, "chars": 9000, "recall": 0.995,
                                           "recall_by_label": {"full_name": {"truth": 200, "caught": 199, "recall": 0.995}},
                                           "leaks": 0, "check_set": "ground-truth", "gate_passed": True})  # fmt: skip
    return ctl, sid, g, run.run_id, recs


def human(rec, value, worker, job_id, tier="private"):
    return Judgment(record_id=rec.record_id, task=TASK, value=value, source="human", tier=tier,
                    annotator=worker, job_id=job_id, at=datetime.now(UTC))  # fmt: skip


# -- runs -------------------------------------------------------------------------------------
def test_runs_list_and_status(pctx):
    ctl, sid, _g, rid, _recs = prelabeled_run(pctx)
    rows = runs.list_runs(pctx, sid)["runs"]
    assert [r["run_id"] for r in rows] == [rid] and rows[0]["status"] == "prelabeled"
    s = runs.status(pctx, rid)
    assert s["shards"] == 2 and s["shards_done"] == 2 and s["records"] == 150
    assert s["chars_per_second"] == 500.0  # 2 shards x 1000 chars over 2 x 2.0 s
    assert (
        s["recall"] == 0.995
        and s["leaks"] == 0
        and s["recall_by_label"]["full_name"]["caught"] == 199
    )
    assert s["mean_confidence"] and 0.85 < s["mean_confidence"] < 0.95
    assert s["gate_passed"] is True and s["jobs"] == []
    with pytest.raises(Refused, match="unknown run"):
        runs.status(pctx, "run_00000000000000000000000000")


def test_runs_wait_returns_on_status_or_stop_state_and_times_out(pctx, monkeypatch):
    ctl, sid, _g, rid, _ = prelabeled_run(pctx)
    assert runs.wait(pctx, rid, ("prelabeled",))["status"] == "prelabeled"
    r2 = h.add_run(ctl, sid, status="parsing")
    with pytest.raises(TimeoutError):
        runs.wait(pctx, r2.run_id, ("prelabeled",), timeout_s=0)
    polls = []

    def sleep(_s):
        polls.append(1)
        ctl.update_run(sid, r2.run_id, status="deidentifying")
        ctl.update_run(sid, r2.run_id, status="failed")

    monkeypatch.setattr(runs, "_sleep", sleep)
    out = runs.wait(pctx, r2.run_id, ("prelabeled",), timeout_s=60, poll_s=1)
    assert out["status"] == "failed" and polls == [1]  # a stop state ends the wait


@pytest.fixture
def machine(pctx):
    sfn = boto3.client("stepfunctions", region_name=oh.REGION)
    arn = sfn.create_state_machine(
        name="refinery-test",
        definition=json.dumps({"StartAt": "A", "States": {"A": {"Type": "Pass", "End": True}}}),
        roleArn="arn:aws:iam::123456789012:role/x",
    )["stateMachineArn"]  # fmt: skip
    pctx._settings = replace(pctx.settings, state_machine_arn=arn)
    return sfn, arn


def test_runs_start_restarts_a_held_run_after_asking(pctx, machine):
    sfn, arn = machine
    ctl, sid, _g, rid, _ = prelabeled_run(pctx)
    st = Storage(pctx.settings)
    st.put_json(
        Zone.QUARANTINE,
        object_key(Zone.QUARANTINE, sid, rid, "upload", "manifest.json"),
        {"files": []},
    )
    st.put_bytes(
        Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "upload", "a.jsonl"), b"raw"
    )
    ctl.update_run(sid, rid, status="labeled")
    with pytest.raises(Refused, match="only runs that are"):
        runs.start(pctx, rid)
    with pytest.raises(Refused, match="only `--from parse`"):
        runs.start(pctx, rid, "label")
    # make it held (the status machine has no way back, which is why start resets it)
    ctl.table.update_item(Key={"pk": f"SUP#{sid}", "sk": f"RUN#{rid}"}, UpdateExpression="SET #s = :h",
                          ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":h": "held"})  # fmt: skip
    with pytest.raises(Refused, match="needs confirmation"):
        runs.start(pctx, rid)
    assert st.list_keys(Zone.CLEAN, f"{sid}/{rid}/shards/")  # still there
    pctx.dry_run = True
    assert runs.start(pctx, rid)["dry_run"]
    assert (
        st.list_keys(Zone.CLEAN, f"{sid}/{rid}/shards/")
        and not sfn.list_executions(stateMachineArn=arn)["executions"]
    )
    pctx.dry_run, pctx.assume_yes = False, True
    res = runs.start(pctx, rid)
    assert res["execution"].startswith(rid + "-r") and res["status"] == "ingested"
    assert ctl.get_run(sid, rid).status == "ingested"
    # derived data replaced, the supplier's upload kept
    assert not st.list_keys(Zone.CLEAN, f"{sid}/{rid}/shards/") and not st.list_keys(
        Zone.LABELED, f"{sid}/{rid}/prelabel/"
    )
    assert st.exists(Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "upload", "a.jsonl"))
    ex = sfn.list_executions(stateMachineArn=arn)["executions"]
    assert [e["name"] for e in ex] == [res["execution"]]
    started = json.loads(sfn.describe_execution(executionArn=ex[0]["executionArn"])["input"])
    assert started == {
        "supplier_id": sid,
        "run_id": rid,
        "dataset_type": "support-tickets",
        "source": "upload",
    }


def test_runs_start_needs_a_finished_upload(pctx, machine):
    ctl, sid, _g = oh.make_supplier_with_grant(pctx.settings)
    run = h.add_run(ctl, sid)  # created, nothing uploaded
    with pytest.raises(Refused, match="no finished upload"):
        runs.start(pctx, run.run_id)


# -- labeling ---------------------------------------------------------------------------------
def test_verify_builds_the_set_starts_a_job_and_remembers_it(pctx, gt):
    ctl, sid, _g, rid, recs = prelabeled_run(pctx)
    out = labeling.verify(pctx, rid, workforce="private", records=30)
    assert out["tier"] == "private" and out["records"] == 30
    assert out["portal_url"] is None
    kw = gt["jobs"][0]
    assert kw["tier"] == "private" and kw["workteam_arn"] == EXTRA["private_workteam_arn"]
    assert kw["label_attribute"] == TASK and kw["role_arn"] == EXTRA["labeling_role_arn"]
    st = Storage(pctx.settings)
    base = object_key(Zone.LABELED, sid, rid, "gt", out["job_id"])
    manifest = [
        json.loads(x)
        for x in st.get_bytes(Zone.LABELED, base + "/manifest.jsonl").decode().splitlines()
    ]
    assert len(manifest) == 30
    low = {r.record_id for i, r in enumerate(recs) if i % 15 == 0}  # model unsure about these
    assert low <= {m["record_id"] for m in manifest}  # low confidence goes first
    assert st.exists(Zone.LABELED, base + "/template.liquid.html")
    job = ctl.get_job(sid, out["job_id"])
    assert (
        job["run_id"] == rid
        and job["status"] == "InProgress"
        and job["job_name"].startswith("rf-test-job-")
    )
    assert ctl.get_run(sid, rid).status == "verifying"
    assert ctl.list_audit(sid)[-1]["action"] == "labeling-started"

    # a second job (another tier) never re-sends records people already saw
    second = labeling.verify(pctx, rid, workforce="private", records=30)
    again = [
        json.loads(x)["record_id"]
        for x in st.get_bytes(
            Zone.LABELED,
            object_key(Zone.LABELED, sid, rid, "gt", second["job_id"], "manifest.jsonl"),
        )
        .decode()
        .splitlines()
    ]
    assert not set(again) & {m["record_id"] for m in manifest} and len(again) == 30


def test_verify_follows_the_grant_and_the_run_state(pctx, gt):
    _ctl, _sid, _g, rid, _ = prelabeled_run(pctx)  # grant allows the private tier only
    with pytest.raises(Refused, match="does not allow the public tier"):
        labeling.verify(pctx, rid, workforce="public", price_usd=0.036)
    assert gt["jobs"] == []
    pctx.dry_run = True
    out = labeling.verify(pctx, rid, workforce="private", records=5)
    assert out["dry_run"] and out["records"] == 5 and gt["jobs"] == []
    ctl, sid, _g2, rid2, _ = prelabeled_run(pctx)
    pctx.dry_run = False
    ctl.update_run(sid, rid2, status="labeled")
    with pytest.raises(Refused, match="is labeled"):
        labeling.verify(pctx, rid2, workforce="private")


def test_verify_uses_the_supplier_sourcing_setting_for_auto(pctx, gt):
    ctl, sid, _g, rid, _ = prelabeled_run(pctx, labeling_tiers=["private", "public"])
    ctl.set_sourcing(sid, {"workforce": "private"})
    assert labeling.verify(pctx, rid, records=3)["tier"] == "private"


def test_label_status_and_stop(pctx, gt):
    ctl, sid, _g, rid, _ = prelabeled_run(pctx)
    jid = labeling.verify(pctx, rid, workforce="private", records=10)["job_id"]
    s = labeling.status(pctx, jid)
    assert (
        s["status"] == "InProgress" and s["counters"] == {"HumanLabeled": 3} and s["run_id"] == rid
    )
    gt["status"] = "Completed"
    assert labeling.status(pctx, jid)["status"] == "Completed"
    assert ctl.get_job(sid, jid)["status"] == "Completed"
    assert labeling.wait_job(pctx, jid, 10)["status"] == "Completed"
    with pytest.raises(Refused, match="unknown labeling job"):
        labeling.status(pctx, "job_nope")
    with pytest.raises(Refused, match="needs confirmation"):
        labeling.stop_job(pctx, jid)


def test_consolidate_merges_humans_into_the_ledger_and_final_records(pctx, gt):
    ctl, sid, _g, rid, recs = prelabeled_run(pctx)
    jid = labeling.verify(pctx, rid, workforce="private", records=30)["job_id"]
    with pytest.raises(Refused, match="still running"):
        labeling.consolidate(pctx, rid)
    assert ctl.get_run(sid, rid).status == "verifying"
    wrong = [r for i, r in enumerate(recs) if i % 15 == 0]  # the model's mistakes
    flagged = recs[1]
    judged = []
    for r in wrong:
        truth = r.labels["truth"][TASK]
        judged += [
            human(r, truth, "w1", jid),
            human(r, truth, "w2", jid),
            human(r, "other", "w3", jid),
        ]
    judged.append(human(flagged, "__pii__", "w1", jid))
    gt["status"], gt["judgments"] = "Completed", judged

    out = labeling.consolidate(pctx, rid)
    assert out["status"] == "labeled" and out["records"] == 150
    assert ctl.get_run(sid, rid).status == "labeled"
    st = Storage(pctx.settings)
    # the human answers are in the ledger, one line each, in the labeled zone
    ledger_key = object_key(Zone.LABELED, sid, rid, "judgments", jid, "part-00000.jsonl.gz")
    lines = gzip.decompress(st.get_bytes(Zone.LABELED, ledger_key)).decode().splitlines()
    assert len(lines) == len(judged) and all(json.loads(x)["source"] == "human" for x in lines)
    # final records carry labels.final and keep the known truth
    final = {}
    for i in range(2):
        for row in st.get_jsonl_gz(
            Zone.LABELED, object_key(Zone.LABELED, sid, rid, "final", f"{i:05d}.jsonl.gz")
        ):
            final[row["record_id"]] = row
    assert len(final) == 150
    for r in wrong:  # humans overruled the model
        assert final[r.record_id]["labels"]["final"][TASK] == r.labels["truth"][TASK]
        assert final[r.record_id]["labels"]["agreement"] == pytest.approx(2 / 3)
    assert final[flagged.record_id]["labels"]["pii_flag"] is True
    assert final[recs[2].record_id]["labels"]["final"][TASK] == recs[2].labels["truth"][TASK]
    assert final[recs[2].record_id]["labels"]["truth"] == recs[2].labels["truth"]
    # statistics: per tier, against the Bitext truth
    labels = ctl.get_run(sid, rid).stats["labels"]
    assert labels["label_tier"] == "model-labeled" and labels["human_labeled"] == len(wrong)
    assert labels["tier_stats"]["private"]["records"] == len(wrong)
    assert labels["tier_stats"]["private"]["accuracy"] == pytest.approx(2 / 3)
    assert labels["tier_stats"]["model"]["accuracy"] < 1.0
    assert labels["accuracy"]["overall"] > 0.99 and labels["excluded_pii"] == 1
    assert ctl.get_job(sid, jid)["consolidated"] is True
    # running it again is safe and gives the same result
    again = labeling.consolidate(pctx, rid)
    assert again["human_labeled"] == len(wrong) and ctl.get_run(sid, rid).status == "labeled"


def test_consolidate_with_no_human_jobs_is_model_labeled(pctx, gt):
    ctl, sid, _g, rid, _recs = prelabeled_run(pctx, n=20, wrong_every=0)
    out = labeling.consolidate(pctx, rid)
    assert out["label_tier"] == "model-labeled" and out["human_labeled"] == 0
    assert ctl.get_run(sid, rid).status == "labeled"


def test_everything_human_checked_is_human_verified(pctx, gt):
    ctl, sid, _g, rid, recs = prelabeled_run(pctx, n=10, wrong_every=0)
    jid = labeling.verify(pctx, rid, workforce="private", records=10)["job_id"]
    gt["status"] = "Completed"
    gt["judgments"] = [human(r, r.labels["truth"][TASK], w, jid) for r in recs for w in ("a", "b")]
    assert labeling.consolidate(pctx, rid)["label_tier"] == "human-verified"


# -- review, publish, share, export -----------------------------------------------------------
def labeled_run(pctx, gt, n=150, **grant):
    ctl, sid, g, rid, recs = prelabeled_run(pctx, n=n, wrong_every=0, **grant)
    jid = labeling.verify(pctx, rid, workforce="private", records=n)["job_id"]
    gt["status"] = "Completed"
    gt["judgments"] = [human(r, r.labels["truth"][TASK], w, jid) for r in recs for w in ("a", "b")]
    labeling.consolidate(pctx, rid)
    return ctl, sid, g, rid, recs


def test_review_export_then_approve_records_the_sample_checksum(pctx, gt, tmp_path):
    ctl, sid, _g, rid, recs = labeled_run(pctx, gt)
    out = review.export(pctx, rid, tmp_path / "pkg")
    assert out["records"] == 50
    body = (tmp_path / "pkg" / "sample.jsonl").read_bytes()
    import hashlib

    assert hashlib.sha256(body).hexdigest() == out["sha256"]
    rows = [json.loads(x) for x in body.decode().splitlines()]
    assert len(rows) == 50 and {"record_id", "texts", "replaced", "source"} <= set(rows[0])
    card = json.loads((tmp_path / "pkg" / "scorecard.json").read_text())
    assert card["recall"] == 0.995 and card["labels"]["label_tier"] == "human-verified"
    again = review.export(pctx, rid, tmp_path / "pkg2")  # same sample every time
    assert again["sha256"] == out["sha256"]

    with pytest.raises(Refused, match="--by"):
        review.approve(pctx, rid, " ")
    res = review.approve(pctx, rid, "Pat Supplier")
    assert res["sha256"] == out["sha256"] and res["status"] == "approved"
    ap = ctl.get_approval(sid, rid)
    assert ap["approved_by"] == "Pat Supplier" and ap["sha256"] == out["sha256"]
    assert ctl.get_run(sid, rid).status == "approved"
    assert review.approve(pctx, rid, "Pat Supplier")["note"] == "already approved"


def test_review_needs_a_consolidated_run(pctx, gt, tmp_path):
    _ctl, _sid, _g, rid, _ = prelabeled_run(pctx)
    with pytest.raises(Refused, match="consolidate"):
        review.export(pctx, rid, tmp_path / "x")
    with pytest.raises(Refused, match="consolidate"):
        review.approve(pctx, rid, "Pat")
    assert not (tmp_path / "x").exists()


def approved(pctx, gt, **kw):
    out = labeled_run(pctx, gt, **kw)
    review.approve(pctx, out[3], "Pat Supplier")
    return out


def test_publish_writes_the_whole_version_and_marks_runs_published(pctx, gt):
    ctl, sid, g, rid, recs = labeled_run(pctx, gt)
    with pytest.raises(Refused, match="no supplier approval"):
        datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    review.approve(pctx, rid, "Pat Supplier")
    for bad, msg in (("2026.12.0", "invalid version"), ("2026.13.1", "invalid version")):
        with pytest.raises(Refused, match=msg):
            datasets.publish(pctx, "support-tickets", bad, [rid])
    with pytest.raises(Refused, match="not business-documents"):
        datasets.publish(pctx, "business-documents", "2026.12.1", [rid])
    with pytest.raises(Refused, match="at least one run"):
        datasets.publish(pctx, "support-tickets", "2026.12.1", [])

    res = datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    assert (
        res["records"] == 150 and res["label_tier"] == "human-verified" and res["pooled"] is False
    )
    st = Storage(pctx.settings)
    key = lambda *p: dataset_key("support-tickets", "2026.12.1", *p)  # noqa: E731
    man = st.get_json(Zone.DATASETS, key("manifest.json"))
    assert (
        man["records"] == 150
        and man["suppliers"] == [sid]
        and man["label_tier"] == "human-verified"
    )
    shard = man["shards"][0]
    assert shard["name"] == "part-00000.jsonl.gz" and shard["records"] == 150
    data = st.get_bytes(Zone.DATASETS, key("shards", shard["name"]))
    import hashlib

    assert hashlib.sha256(data).hexdigest() == shard["sha256"] and len(data) == shard["bytes"]
    row = gzip.decompress(data).decode().splitlines()[0]
    first = json.loads(row)
    assert set(first) == {"messages", "metadata"} and first["metadata"]["label"]
    assert "truth" not in row and "supplier_id" not in row  # buyer-facing rows hold no internals
    score = st.get_json(Zone.DATASETS, key("scorecard.json"))
    assert (
        score["recall"]["overall"] == pytest.approx(0.995) and score["recall"]["threshold"] == 0.99
    )
    assert score["recall"]["by_type"]["full_name"] == pytest.approx(0.995)
    assert score["label_tier"] == "human-verified" and score["source_mix"] == {"bitext": 150}
    assert score["duplicate_rate"] == 0 and score["label_accuracy"]["overall"] == 1.0
    lineage = st.get_json(Zone.DATASETS, key("lineage.json"))
    assert lineage["shards"][0]["suppliers"] == [sid] and lineage["shards"][0]["grants"] == [
        g.grant_id
    ]
    assert lineage["shards"][0]["runs"] == [rid]
    assert "human-verified" in st.get_bytes(Zone.DATASETS, key("dataset_card.md")).decode()
    audit = st.get_json(Zone.DATASETS, key("audit.json"))
    assert (
        audit["approvals"][rid]["approved_by"] == "Pat Supplier"
        and audit["pooling"] == "single-supplier"
    )
    assert ctl.get_run(sid, rid).status == "published"
    assert "dataset-published" in [a["action"] for a in ctl.list_audit(sid)]
    with pytest.raises(Refused, match="already published"):
        datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    # an already published run can go into the next version
    assert datasets.publish(pctx, "support-tickets", "2026.12.2", [rid])["records"] == 150


def test_publish_excludes_flagged_records_and_falls_back_to_model_labels(pctx, gt):
    ctl, sid, _g, rid, recs = prelabeled_run(pctx, n=40, wrong_every=0)
    jid = labeling.verify(pctx, rid, workforce="private", records=40)["job_id"]
    gt["status"] = "Completed"
    gt["judgments"] = [human(recs[0], "__pii__", "a", jid)]
    labeling.consolidate(pctx, rid)
    review.approve(pctx, rid, "Pat")
    res = datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    assert res["records"] == 39 and res["excluded_flagged_records"] == 1
    # without final shards the model labels are used and the tier says so
    st = Storage(pctx.settings)
    for k in st.list_keys(Zone.LABELED, f"{sid}/{rid}/final/"):
        st.s3.delete_object(Bucket=pctx.settings.bucket("labeled"), Key=k)
    res = datasets.publish(pctx, "support-tickets", "2026.12.2", [rid])
    assert res["records"] == 40 and res["label_tier"] == "model-labeled"


def test_publish_refuses_to_pool_without_every_grant(pctx, gt):
    _c1, s1, _g1, r1, _ = approved(pctx, gt, n=20, pooling=True)
    _c2, s2, _g2, r2, _ = approved(pctx, gt, n=20)  # no pooling grant
    with pytest.raises(Refused, match=f"pooling-not-granted:{s2}"):
        datasets.publish(pctx, "support-tickets", "2026.12.1", [r1, r2])
    c3, s3, _g3, r3, _ = approved(pctx, gt, n=20, pooling=True)
    res = datasets.publish(pctx, "support-tickets", "2026.12.1", [r1, r3])
    assert res["pooled"] is True and sorted(res["suppliers"]) == sorted([s1, s3])
    lineage = Storage(pctx.settings).get_json(
        Zone.DATASETS, dataset_key("support-tickets", "2026.12.1", "lineage.json")
    )
    assert [x["suppliers"] for x in lineage["shards"]] == [
        [s1],
        [s3],
    ]  # a shard never mixes suppliers


def test_publish_needs_an_active_grant(pctx, gt):
    ctl, sid, g, rid, _ = approved(pctx, gt, n=10)
    ctl.revoke_grant(sid, g.grant_id)
    with pytest.raises(Refused, match="no active grant"):
        datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])


def test_verify_detects_a_changed_shard(pctx, gt):
    _ctl, _sid, _g, rid, _ = approved(pctx, gt, n=30)
    datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    ok = datasets.verify(pctx, "support-tickets", "2026.12.1")
    assert ok["ok"] and ok["records"] == 30 and ok["shards_checked"] == 1
    st = Storage(pctx.settings)
    key = dataset_key("support-tickets", "2026.12.1", "shards", "part-00000.jsonl.gz")
    st.put_bytes(Zone.DATASETS, key, st.get_bytes(Zone.DATASETS, key) + b"x")
    bad = datasets.verify(pctx, "support-tickets", "2026.12.1")
    assert not bad["ok"] and "sha256 differs" in bad["problems"][0]
    with pytest.raises(Refused, match="does not exist"):
        datasets.verify(pctx, "support-tickets", "2030.01.1")


def test_share_needs_a_license_and_the_link_works_with_the_real_broker(pctx, gt):
    _ctl, _sid, _g, rid, _ = approved(pctx, gt, n=30)
    datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    bid = buyers.add_buyer(pctx, "PoC Buyer")["buyer_id"]
    with pytest.raises(Refused, match="no license"):
        datasets.share(pctx, "support-tickets", "2026.12.1", bid)
    buyers.add_license(pctx, bid, "support-tickets", "2026.12.2")
    with pytest.raises(Refused, match="no license"):  # a different version
        datasets.share(pctx, "support-tickets", "2026.12.1", bid)
    buyers.add_license(pctx, bid, "support-tickets", "*")
    with pytest.raises(Refused, match="unknown buyer"):
        datasets.share(pctx, "support-tickets", "2026.12.1", "buy_nope")
    with pytest.raises(Refused, match="does not exist"):
        datasets.share(pctx, "support-tickets", "2030.01.1", bid)
    res = datasets.share(pctx, "support-tickets", "2026.12.1", bid, days=3)
    token = res["url"].rsplit("/", 1)[1]
    assert res["url"] == f"https://broker.example.test/d/{token}"
    ctl = Control(pctx.settings)
    assert ctl.get_token(token)["direction"] == "download"
    share = ctl.get_share(res["share_id"])
    assert share["buyer"] == bid and share["version"] == "2026.12.1"

    # the deployed broker accepts this share: list the files and ask for one link
    def call(method, path, body=None):
        r = link_broker.handler({"requestContext": {"http": {"method": method}}, "rawPath": path,
                                 "rawQueryString": "", "body": json.dumps(body) if body else "",
                                 "isBase64Encoded": False})  # fmt: skip
        return r["statusCode"], json.loads(r["body"])

    code, files = call("GET", f"/d/{token}/files")
    assert code == 200 and files["version"] == "2026.12.1"
    assert {f["name"] for f in files["files"]} >= {
        "part-00000.jsonl.gz",
        "manifest.json",
        "scorecard.json",
    }
    code, link = call("POST", f"/d/{token}/link", {"name": "part-00000.jsonl.gz"})
    assert code == 200 and link["url"].startswith("https://")


def test_export_fireworks_lines_hold_only_messages(pctx, gt):
    _ctl, _sid, _g, rid, recs = approved(pctx, gt, n=200)
    datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    out = pctx.config_dir / "export"
    tr = datasets.export(
        pctx, "support-tickets", "2026.12.1", profile="fireworks", split="train", dest=str(out)
    )
    ev = datasets.export(
        pctx, "support-tickets", "2026.12.1", profile="fireworks", split="eval", dest=str(out)
    )
    assert tr["lines"] + ev["lines"] == 200 and 5 <= ev["lines"] <= 40  # about 10 percent
    lines = [json.loads(x) for x in (out / "train.jsonl").read_text().splitlines()]
    assert len(lines) == tr["lines"] and tr["data_path"] == str(out / "train.jsonl")
    for line in lines:
        assert set(line) == {"messages"}
        assert [m["role"] for m in line["messages"]] == ["system", "user", "assistant"]
        assert all(set(m) == {"role", "content"} for m in line["messages"])
    first = lines[0]["messages"]
    assert "Categories:" in first[0]["content"] and first[2]["content"] in oh.categories()
    assert "Agent reply" not in json.dumps(lines)  # the agent's answer is never part of the prompt
    ids = [json.loads(x) for x in (out / "train.ids.jsonl").read_text().splitlines()]
    assert [i["label"] for i in ids] == [line["messages"][2]["content"] for line in lines]
    assert all(set(i) == {"record_id", "label"} for i in ids)
    eval_ids = {
        json.loads(x)["record_id"] for x in (out / "eval.ids.jsonl").read_text().splitlines()
    }
    assert not eval_ids & {i["record_id"] for i in ids}  # the split is disjoint ...
    again = datasets.export(
        pctx, "support-tickets", "2026.12.1", profile="fireworks", split="eval", dest=str(out / "b")
    )
    assert again["sha256"] == ev["sha256"]  # ... and deterministic


def test_export_default_profile_and_s3_destinations(pctx, gt):
    _ctl, _sid, _g, rid, _ = approved(pctx, gt, n=100)
    datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    art = pctx.settings.bucket("artifacts")
    res = datasets.export(pctx, "support-tickets", "2026.12.1", profile="default", split="eval",
                          dest=f"s3://{art}/runs/trn_1/data/eval/")  # fmt: skip
    st = Storage(pctx.settings)
    rows = [
        json.loads(x)
        for x in st.get_bytes(Zone.ARTIFACTS, "runs/trn_1/data/eval/eval.jsonl")
        .decode()
        .splitlines()
    ]
    assert (
        res["data_uri"] == f"s3://{art}/runs/trn_1/data/eval/eval.jsonl"
        and len(rows) == res["lines"]
    )
    assert set(rows[0]) == {"messages", "metadata"} and "ids_uri" not in res
    with pytest.raises(Refused, match="must be inside"):
        datasets.export(
            pctx, "support-tickets", "2026.12.1", dest=f"s3://{pctx.settings.bucket('clean')}/x/"
        )
    pctx.dry_run = True
    res = datasets.export(
        pctx, "support-tickets", "2026.12.1", profile="default", dest=str(pctx.config_dir / "dry")
    )
    assert res["dry_run"] and not (pctx.config_dir / "dry").exists()


def test_export_refuses_a_split_too_small_for_fireworks(pctx, gt, monkeypatch):
    _ctl, _sid, _g, rid, _ = approved(pctx, gt, n=12)
    datasets.publish(pctx, "support-tickets", "2026.12.1", [rid])
    # Record ids are time-based, so pin the split: every record lands in train, eval is empty.
    monkeypatch.setattr(datasets, "_split_bucket", lambda rid: 0.99)
    with pytest.raises(Refused, match="at least 3"):
        datasets.export(
            pctx, "support-tickets", "2026.12.1", split="eval", dest=str(pctx.config_dir / "e")
        )
    for bad in ({"profile": "x"}, {"split": "test"}):
        with pytest.raises(Refused):
            datasets.export(
                pctx, "support-tickets", "2026.12.1", dest=str(pctx.config_dir / "e"), **bad
            )


def test_parse_ref():
    assert datasets.parse_ref("support-tickets@2026.12.1") == ("support-tickets", "2026.12.1")
    for bad in ("support-tickets", "x@y", "support-tickets@2026.12"):
        with pytest.raises(Refused):
            datasets.parse_ref(bad)
