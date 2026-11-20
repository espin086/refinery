import time
from datetime import UTC, date, datetime, timedelta

import pytest
from botocore.exceptions import ClientError

from refinery.core.models import Grant
from tests.aws import helpers as h


def test_supplier_roundtrip(control):
    sid = h.nid("sup")
    control.put_supplier(sid, "Acme", {"a": 1.5}, "arn:key", "Y3Q=")
    s = control.get_supplier(sid)
    assert s["name"] == "Acme" and s["profile"] == {"a": 1.5} and s["secret_ct"] == "Y3Q="  # noqa: S105
    assert s["sourcing"]["rule"] == "internal-first"
    assert [x["supplier_id"] for x in control.list_suppliers()] == [sid]
    merged = control.set_sourcing(sid, {"workforce": "private"})
    assert merged["workforce"] == "private" and merged["rule"] == "internal-first"
    assert control.get_supplier(h.nid("sup")) is None


def test_grants_active_and_revoke(control):
    sid = h.nid("sup")
    g = h.add_grant(control, sid)
    h.add_grant(control, sid, uses=["eval"], starts=date(2021, 1, 1))
    assert len(control.list_grants(sid)) == 2
    assert control.active_grant(sid, "training", date(2025, 1, 1)).grant_id == g.grant_id
    assert control.active_grant(sid, "training", date(2019, 1, 1)) is None
    assert control.active_grant(sid, "resale", date(2025, 1, 1)) is None
    control.revoke_grant(sid, g.grant_id)
    assert control.active_grant(sid, "training", date(2025, 1, 1)) is None
    with pytest.raises(ClientError):
        control.revoke_grant(sid, h.nid("grt"))


def test_grant_expired(control):
    sid = h.nid("sup")
    control.put_grant(
        Grant(
            grant_id=h.nid("grt"),
            supplier_id=sid,
            uses=["training"],
            starts=date(2020, 1, 1),
            ends=date(2020, 12, 31),
            agreement_sha256="0" * 64,
        )
    )
    assert control.active_grant(sid, "training", date(2021, 1, 1)) is None


def test_run_lifecycle_and_transitions(control):
    sid = h.nid("sup")
    run = h.add_run(control, sid)
    assert control.find_run(run.run_id).supplier_id == sid
    assert control.find_run(h.nid("run")) is None
    r = control.update_run(sid, run.run_id, status="ingested", stats={"rate": 1.5})
    assert r.status == "ingested"
    r = control.update_run(sid, run.run_id, stats={"records": 3})
    assert r.stats == {"rate": 1.5, "records": 3}
    assert control.get_run(sid, run.run_id).stats["rate"] == 1.5
    with pytest.raises(ValueError):
        control.update_run(sid, run.run_id, status="published")
    control.update_run(sid, run.run_id, status="failed")
    with pytest.raises(ValueError):
        control.update_run(sid, run.run_id, status="parsing")
    assert [x.run_id for x in control.list_runs(sid)] == [run.run_id]
    assert [x.run_id for x in control.list_runs()] == [run.run_id]


def test_audit_is_append_only(control, monkeypatch):
    sid = h.nid("sup")
    e1 = control.audit(sid, "a", "me", {"k": 1})
    control.audit(sid, "b", "me", {})
    rows = control.list_audit(sid)
    assert [r["action"] for r in rows] == ["a", "b"] and rows[0]["event_id"] == e1
    # Writing the same sort key again must be refused.
    sk = f"AUDIT#{rows[0]['at']}#{e1}"
    with pytest.raises(ClientError) as ei:
        control.table.put_item(
            Item={"pk": f"SUP#{sid}", "sk": sk, "action": "tamper"},
            ConditionExpression="attribute_not_exists(pk)",
        )
    assert ei.value.response["Error"]["Code"] == "ConditionalCheckFailedException"


def test_token_lifecycle(control):
    exp = int(time.time()) + 600
    raw = control.create_token("upload", "sup_x", "run_x", exp, 2, 1000)
    assert len(raw) >= 43
    t = control.get_token(raw)
    assert t["direction"] == "upload" and t["uses_left"] == 2 and t["run_id"] == "run_x"
    assert "pk" not in t
    assert control.get_token("nope") is None
    control.update_token(raw, upload_id="u1", object_key="k")
    assert control.get_token(raw)["upload_id"] == "u1"
    control.register_upload(raw, "u2", "k2")
    assert control.get_token(raw)["uploads"] == {"u2": "k2"}
    assert control.consume_token(raw) and control.consume_token(raw)
    assert control.get_token(raw) is None  # used up
    assert not control.consume_token(raw)


def test_token_expiry_and_revocation(control):
    old = control.create_token("upload", "sup_x", "run_x", int(time.time()) - 1, 1, 10)
    assert control.get_token(old) is None
    a = control.create_token("upload", "sup_x", "run_r", int(time.time()) + 600, 1, 10)
    b = control.create_token("upload", "sup_x", "run_r", int(time.time()) + 600, 1, 10)
    c = control.create_token("download", "buy_x", "shr_1", int(time.time()) + 600, 5, 0)
    assert control.revoke_tokens_for("run_r") == 2
    assert control.get_token(a) is None and control.get_token(b) is None
    assert control.get_token(c)["share_id"] == "shr_1"
    with pytest.raises(ValueError):
        control.create_token("sideways", "s", "r", 1, 1, 1)


def test_jobs_approvals_buyers_shares(control):
    sid = h.nid("sup")
    control.put_job(
        sid, {"job_id": "job_1", "run_id": "run_a", "tier": "private", "agreement": 0.9}
    )
    control.put_job(sid, {"job_id": "job_2", "run_id": "run_b"})
    assert control.get_job(sid, "job_1")["agreement"] == 0.9
    assert [j["job_id"] for j in control.list_jobs(sid, "run_a")] == ["job_1"]
    assert len(control.list_jobs(sid)) == 2
    control.put_approval(sid, "run_a", "jj", "ab" * 32)
    assert control.get_approval(sid, "run_a")["approved_by"] == "jj"
    assert control.get_approval(sid, "run_zz") is None
    control.put_buyer("buy_1", "Buyer")
    control.put_license("buy_1", "support-tickets", "*", ["training"], None)
    assert control.get_license("buy_1", "support-tickets")["versions"] == "*"
    control.put_license("buy_1", "x-type", ["2026.01.1"], ["training"], "2030-01-01")
    assert control.get_license("buy_1", "x-type")["versions"] == ["2026.01.1"]
    control.put_share(
        {
            "share_id": "shr_1",
            "buyer": "buy_1",
            "dataset_type": "t",
            "version": "2026.01.1",
            "expires": 99,
            "created": 1,
        }
    )
    assert control.get_share("shr_1")["buyer"] == "buy_1"
    assert control.get_share("shr_2") is None
    _ = (UTC, datetime, timedelta)
