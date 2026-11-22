# ruff: noqa: RUF059
import gzip
import json

import boto3
import pytest

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.core.keys import Zone, object_key
from refinery.handlers import deidentify, finalize, gate, parse, start_run
from tests.aws import helpers as h

TEXT1 = "Hi, I am Jane Doe, email jane.doe@example.org, phone 415-555-0182. Order stuck."
TEXT2 = "Jane Doe again: please cancel. Contact jane.doe@example.org."


@pytest.fixture
def world(env):
    control = Control(env)
    sid = h.create_supplier(env, control)
    h.add_grant(control, sid)
    run = h.add_run(control, sid)
    return env, control, sid, run.run_id


def ev(sid, rid, **kw):
    return {"supplier_id": sid, "run_id": rid, "dataset_type": "support-tickets", **kw}


def rows():
    return [
        h.nemotron_row("u1", TEXT1, ("Jane Doe", "full_name"), ("jane.doe@example.org", "email")),
        h.gretel_row(TEXT2, ("Jane Doe", "full_name")),
        h.bitext_row("cancel my order", "Sure, it is cancelled."),
    ]


def test_parse_ok_writes_shards_and_truth(world, monkeypatch):
    env, control, sid, rid = world
    monkeypatch.setenv("REFINERY_SHARD_BYTES", "400")
    h.write_upload(env, sid, rid, rows())
    out = parse.handler(ev(sid, rid))
    assert out["ok"] and out["records"] == 3 and out["shards"] == list(range(len(out["shards"])))
    assert len(out["shards"]) >= 2
    st = Storage(env)
    keys = st.list_keys(Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "shards") + "/")
    assert len(keys) == len(out["shards"])
    truth = st.list_keys(Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "truth") + "/")
    assert truth and all(k.endswith(".jsonl.gz") for k in truth)
    recs = [r for k in keys for r in st.get_jsonl_gz(Zone.QUARANTINE, k)]
    assert recs[0]["source"] == "nemotron" and recs[1]["source"] == "gretel"
    assert recs[2]["source"] == "bitext"
    run = control.get_run(sid, rid)
    assert run.status == "deidentifying" and run.stats["records"] == 3


def test_parse_gz_upload(world):
    env, control, sid, rid = world
    h.write_upload(env, sid, rid, rows(), name="data.jsonl.gz")
    assert parse.handler(ev(sid, rid))["records"] == 3


def test_parse_integrity_failure(world):
    env, control, sid, rid = world
    h.write_upload(env, sid, rid, rows(), claimed_sha="0" * 64)
    out = parse.handler(ev(sid, rid))
    assert out["ok"] is False and out["reason"] == "sha256" and out["shards"] == []
    assert control.get_run(sid, rid).status == "integrity-failed"
    st = Storage(env)
    assert (
        st.list_keys(Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "shards") + "/") == []
    )
    assert any(a["action"] == "integrity-failed" for a in control.list_audit(sid))


def test_parse_size_mismatch_and_max_file(world, monkeypatch):
    env, control, sid, rid = world
    h.write_upload(env, sid, rid, rows(), claimed_bytes=5)
    assert parse.handler(ev(sid, rid))["reason"] == "size"
    run2 = h.add_run(control, sid)
    h.write_upload(env, sid, run2.run_id, rows())
    monkeypatch.setenv("REFINERY_MAX_FILE_BYTES", "10")
    assert parse.handler(ev(sid, run2.run_id))["reason"] == "too-large"


def test_parse_gzip_expansion_ratio(world):
    env, control, sid, rid = world
    bomb = gzip.compress((json.dumps({"text": "a" * 5_000_000}) + "\n").encode())
    assert len(bomb) * 50 < 5_000_000
    h.write_upload(env, sid, rid, None, name="bomb.jsonl.gz", raw=bomb)
    out = parse.handler(ev(sid, rid))
    assert out["ok"] is False and out["reason"] == "expansion-ratio"
    assert control.get_run(sid, rid).status == "integrity-failed"


def test_parse_no_grant(env):
    control = Control(env)
    sid = h.create_supplier(env, control)
    run = h.add_run(control, sid)
    h.write_upload(env, sid, run.run_id, rows())
    out = parse.handler(ev(sid, run.run_id))
    assert out["ok"] is False and out["reason"] == "no-grant"
    assert control.get_run(sid, run.run_id).status == "no-grant"


def test_parse_emits_metrics_without_text(world, capsys):
    env, control, sid, rid = world
    h.write_upload(env, sid, rid, rows())
    parse.handler(ev(sid, rid))
    out = capsys.readouterr().out
    assert '"Namespace": "Refinery"' in out and '"Dimensions": [["stage", "dataset_type"]]' in out
    for needle in ("Jane", "jane.doe", "415-555"):
        assert needle not in out


def _stub(monkeypatch, values):
    monkeypatch.setattr(deidentify, "detector_factory", lambda s: [h.StubNER(values)])


def test_deidentify_consistent_surrogates_no_raw_left(world, monkeypatch, capsys):
    env, control, sid, rid = world
    monkeypatch.setenv("REFINERY_SHARD_BYTES", "300")
    _stub(monkeypatch, {"Jane Doe": "PERSON"})
    h.write_upload(env, sid, rid, rows())
    p = parse.handler(ev(sid, rid))
    results = [deidentify.handler(ev(sid, rid, shard=i)) for i in p["shards"]]
    assert sum(r["records"] for r in results) == 3
    assert all(set(r) >= {"shard", "records", "chars", "seconds"} for r in results)
    st = Storage(env)
    clean = [
        r
        for i in p["shards"]
        for r in st.get_jsonl_gz(
            Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "shards", f"{i:05d}.jsonl.gz")
        )
    ]
    blob = json.dumps(clean)
    for raw in ("Jane Doe", "jane.doe@example.org", "415-555-0182"):
        assert raw not in blob
    names = [r["content"]["messages"][0]["text"].split(",")[0] for r in clean[:1]]
    t1 = clean[0]["content"]["messages"][0]["text"]
    t2 = clean[1]["content"]["messages"][0]["text"]
    sur = t1.split("I am ")[1].split(",")[0]
    assert t2.startswith(sur + " again")  # same person, same surrogate, across shards
    assert len(p["shards"]) >= 2 and names
    assert clean[0]["deid"]["entities"] == 3 and clean[0]["deid"]["detectors"][-1] == "stub-ner"
    stats = st.get_json(Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "deid", "00000.json"))
    assert stats["recall"]["recall"] == 1.0
    logs = capsys.readouterr().out
    assert "Jane" not in logs and sur not in logs


def test_gate_passes(world, monkeypatch):
    env, control, sid, rid = world
    _stub(monkeypatch, {"Jane Doe": "PERSON"})
    h.write_upload(env, sid, rid, rows())
    p = parse.handler(ev(sid, rid))
    for i in p["shards"]:
        deidentify.handler(ev(sid, rid, shard=i))
    g = gate.handler(ev(sid, rid))
    assert g == {"passed": True, "recall": 1.0, "leaks": 0, "check_set": "ground-truth"}
    run = control.get_run(sid, rid)
    assert run.status == "gated" and run.stats["leaks"] == 0


def test_gate_holds_on_low_recall(world, monkeypatch):
    env, control, sid, rid = world
    monkeypatch.setenv("REFINERY_RECALL_GATE", "enforce")
    _stub(monkeypatch, {})  # NER finds nothing; the email rule still catches the email
    h.write_upload(env, sid, rid, rows())
    p = parse.handler(ev(sid, rid))
    for i in p["shards"]:
        deidentify.handler(ev(sid, rid, shard=i))
    g = gate.handler(ev(sid, rid))
    assert g["passed"] is False and g["recall"] < 0.99 and g["leaks"] >= 1


def test_gate_leak_alone_fails(world, monkeypatch):
    env, control, sid, rid = world
    monkeypatch.setenv("REFINERY_RECALL_GATE", "enforce")
    _stub(monkeypatch, {"Jane Doe": "PERSON"})
    h.write_upload(env, sid, rid, rows())
    p = parse.handler(ev(sid, rid))
    for i in p["shards"]:
        deidentify.handler(ev(sid, rid, shard=i))
    st = Storage(env)
    key = object_key(Zone.CLEAN, sid, rid, "shards", "00000.jsonl.gz")
    recs = st.get_jsonl_gz(Zone.CLEAN, key)
    recs[0]["content"]["messages"][0]["text"] += " Jane Doe"  # sneak an original back in
    st.put_jsonl_gz(Zone.CLEAN, key, recs)
    g = gate.handler(ev(sid, rid))
    assert g["recall"] == 1.0 and g["leaks"] == 1 and g["passed"] is False


def test_gate_without_truth_passes_with_check_set_none(world, monkeypatch):
    env, control, sid, rid = world
    _stub(monkeypatch, {})
    h.write_upload(env, sid, rid, [h.bitext_row("hi", "there")])
    p = parse.handler(ev(sid, rid))
    for i in p["shards"]:
        deidentify.handler(ev(sid, rid, shard=i))
    g = gate.handler(ev(sid, rid))
    assert g["passed"] is True and g["check_set"] == "none" and g["recall"] is None


def test_gate_refuses_after_integrity_failure(world):
    env, control, sid, rid = world
    h.write_upload(env, sid, rid, rows(), claimed_sha="1" * 64)
    parse.handler(ev(sid, rid))
    assert gate.handler(ev(sid, rid))["passed"] is False


def test_finalize_modes(world, monkeypatch):
    env, control, sid, rid = world
    topic = boto3.client("sns", region_name=h.REGION).create_topic(Name="notice")["TopicArn"]
    monkeypatch.setenv("REFINERY_SNS_NOTICE_ARN", topic)
    control.update_run(sid, rid, status="parsing")
    control.update_run(sid, rid, status="deidentifying")
    control.update_run(sid, rid, status="gated")
    out = finalize.handler(ev(sid, rid, mode="held", gate={"passed": False, "recall": 0.5}))
    assert out["status"] == "held"
    # a held run can be released; "ready" follows
    control.update_run(sid, rid, status="clean")
    out = finalize.handler(ev(sid, rid, mode="ready", gate={"passed": True}))
    assert out["status"] == "prelabeled"
    out = finalize.handler(ev(sid, rid, mode="failed", error={"Error": "Boom", "Cause": "x"}))
    assert out["status"] == "failed"  # failure is reachable from any live state
    actions = [a["action"] for a in control.list_audit(sid)]
    assert actions == ["run-held", "run-ready", "run-failed"]


def test_finalize_failed_and_ready_walk(world):
    env, control, sid, rid = world
    for s in ("parsing", "deidentifying", "gated"):
        control.update_run(sid, rid, status=s)
    assert finalize.handler(ev(sid, rid, mode="ready", gate={}))["status"] == "prelabeled"
    r2 = h.add_run(control, sid)
    assert (
        finalize.handler(ev(sid, r2.run_id, mode="failed", error={"Error": "E"}))["status"]
        == "failed"
    )
    with pytest.raises(ValueError):
        finalize.handler(ev(sid, rid, mode="nope"))


def _sfn(env, monkeypatch):
    sfn = boto3.client("stepfunctions", region_name=h.REGION)
    arn = sfn.create_state_machine(
        name="p",
        definition=json.dumps({"StartAt": "A", "States": {"A": {"Type": "Pass", "End": True}}}),
        roleArn="arn:aws:iam::123456789012:role/x",
    )["stateMachineArn"]
    monkeypatch.setenv("REFINERY_STATE_MACHINE_ARN", arn)
    return sfn, arn


def _sqs_event(sid, rid):
    body = {
        "detail": {"bucket": {"name": "b"}, "object": {"key": f"{sid}/{rid}/upload/manifest.json"}}
    }
    return {"Records": [{"messageId": "m1", "body": json.dumps(body)}]}


def test_start_run_starts_and_is_idempotent(world, monkeypatch):
    env, control, sid, rid = world
    sfn, arn = _sfn(env, monkeypatch)
    out = start_run.handler(_sqs_event(sid, rid))
    assert out["results"] == [{"started": rid}] and out["batchItemFailures"] == []
    assert control.get_run(sid, rid).status == "ingested"
    execs = sfn.list_executions(stateMachineArn=arn)["executions"]
    assert [e["name"] for e in execs] == [rid]
    inp = json.loads(sfn.describe_execution(executionArn=execs[0]["executionArn"])["input"])
    assert inp == {
        "supplier_id": sid,
        "run_id": rid,
        "dataset_type": "support-tickets",
        "source": "upload",
    }
    start_run.handler(_sqs_event(sid, rid))  # duplicate delivery: Step Functions dedupes by name
    assert len(sfn.list_executions(stateMachineArn=arn)["executions"]) == 1


def test_start_run_no_grant(env, monkeypatch):
    control = Control(env)
    sid = h.create_supplier(env, control)
    run = h.add_run(control, sid)
    sfn, arn = _sfn(env, monkeypatch)
    out = start_run.handler(_sqs_event(sid, run.run_id))
    assert out["results"][0]["skipped"] == "no-grant"
    assert control.get_run(sid, run.run_id).status == "no-grant"
    assert sfn.list_executions(stateMachineArn=arn)["executions"] == []
    assert any(a["action"] == "run-refused" for a in control.list_audit(sid))


def test_start_run_ignores_other_keys(world, monkeypatch):
    env, control, sid, rid = world
    _sfn(env, monkeypatch)
    ev_ = {
        "Records": [
            {
                "messageId": "m",
                "body": json.dumps(
                    {"detail": {"object": {"key": f"{sid}/{rid}/upload/data.jsonl"}}}
                ),
            }
        ]
    }
    assert start_run.handler(ev_)["results"] == [{"skipped": "not-a-manifest"}]


def test_detector_factory_follows_the_ner_setting(env):
    # Issue #25: the second scan is opt-in; the default stays PII detection alone.
    names = lambda ner: [d.name for d in deidentify._default_factory(h.make_settings(ner=ner))]  # noqa: E731
    assert names("comprehend") == ["comprehend"]
    assert names("comprehend+entities") == ["comprehend", "comprehend-entities"]
    assert names("none") == []


def test_cross_check_setting_needs_the_model_folder(env, monkeypatch):
    # Issue #27: this setting only works in the container image that carries the model.
    deidentify._cross_checked.cache_clear()
    monkeypatch.delenv("REFINERY_GLINER_MODEL_DIR", raising=False)
    with pytest.raises(RuntimeError, match="REFINERY_GLINER_MODEL_DIR"):
        deidentify._default_factory(h.make_settings(ner="comprehend+entities+gliner"))
    monkeypatch.setenv("REFINERY_GLINER_MODEL_DIR", "/opt/gliner-model")
    deidentify._cross_checked.cache_clear()
    names = [
        d.name
        for d in deidentify._default_factory(h.make_settings(ner="comprehend+entities+gliner"))
    ]
    assert names == ["comprehend", "comprehend-entities+gliner"]
    deidentify._cross_checked.cache_clear()


def test_gate_records_low_recall_without_holding_by_default(world, monkeypatch):
    # The recall gate measures and records; it holds a run only when set to enforce.
    env, control, sid, rid = world
    monkeypatch.delenv("REFINERY_RECALL_GATE", raising=False)
    _stub(monkeypatch, {})  # NER finds nothing, so recall is low and an original leaks
    h.write_upload(env, sid, rid, rows())
    p = parse.handler(ev(sid, rid))
    for i in p["shards"]:
        deidentify.handler(ev(sid, rid, shard=i))
    g = gate.handler(ev(sid, rid))
    assert g["passed"] is True and g["recall"] < 0.99 and g["leaks"] >= 1
    stats = control.get_run(sid, rid).stats
    assert stats["gate_mode"] == "record" and stats["meets_recall_bar"] is False
    assert stats["recall"] == g["recall"] and stats["recall_by_label"]


def test_open_model_setting_uses_the_threshold_and_needs_the_model_folder(env, monkeypatch):
    # The chosen setting: Comprehend PII detection first, the open model second.
    deidentify._open_model.cache_clear()
    monkeypatch.delenv("REFINERY_GLINER_MODEL_DIR", raising=False)
    settings = h.make_settings(ner="comprehend+gliner")
    with pytest.raises(RuntimeError, match="REFINERY_GLINER_MODEL_DIR"):
        deidentify._default_factory(settings)
    monkeypatch.setenv("REFINERY_GLINER_MODEL_DIR", "/opt/gliner-model")
    monkeypatch.setenv("REFINERY_GLINER_THRESHOLD", "0.8")
    deidentify._open_model.cache_clear()
    pii, model = deidentify._default_factory(settings)
    assert (pii.name, model.name, model.threshold) == ("comprehend", "gliner", 0.8)
    deidentify._open_model.cache_clear()
