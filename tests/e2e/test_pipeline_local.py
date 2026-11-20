"""Whole pipeline in process against moto: parse -> deidentify -> gate -> finalize."""

import json

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.core.keys import Zone, object_key
from refinery.handlers import deidentify, finalize, gate, parse
from tests.aws import helpers as h

NEM1 = (
    "Dear Ms. Alvarez Ruiz, your account number: 88231177 at 12 Main St, Austin. Call 512-555-0147."
)
NEM2 = "Memo to Alvarez Ruiz from Orion Freight Ltd. regarding invoice 4471, due 2026-03-09."
GRE1 = (
    "Ticket from Priya Natarajan (priya.n@example.org): "
    "my card 4111 1111 1111 1111 was charged twice."
)
GRE2 = "Priya Natarajan wrote again about the double charge."

PERSONS = {
    "Alvarez Ruiz": "PERSON",
    "Priya Natarajan": "PERSON",
    "Orion Freight Ltd.": "ORGANIZATION",
    "12 Main St": "ADDRESS",
    "88231177": "ACCOUNT_NUMBER",
    "2026-03-09": "DATE",
}


def test_pipeline_end_to_end(env, monkeypatch):
    monkeypatch.setenv("REFINERY_SHARD_BYTES", "500")
    monkeypatch.setattr(deidentify, "detector_factory", lambda s: [h.StubNER(PERSONS)])
    control = Control(env)
    sid = h.create_supplier(env, control)
    h.add_grant(control, sid)
    run = h.add_run(control, sid)
    rid = run.run_id
    rows = [
        h.nemotron_row(
            "n1",
            NEM1,
            ("Alvarez Ruiz", "full_name"),
            ("88231177", "customer_id"),
            ("12 Main St", "street_address"),
            ("512-555-0147", "phone_number"),
        ),
        h.nemotron_row(
            "n2",
            NEM2,
            ("Alvarez Ruiz", "full_name"),
            ("Orion Freight Ltd.", "company_name"),
            ("2026-03-09", "date"),
        ),
        h.gretel_row(
            GRE1,
            ("Priya Natarajan", "name"),
            ("priya.n@example.org", "email"),
            ("4111 1111 1111 1111", "credit_card_number"),
        ),
        h.gretel_row(GRE2, ("Priya Natarajan", "name")),
        h.bitext_row("I want to cancel order 5", "I can help with that."),
    ]
    h.write_upload(env, sid, rid, rows, name="upload.jsonl.gz")

    p = parse.handler({"supplier_id": sid, "run_id": rid, "dataset_type": "support-tickets"})
    assert p["ok"] and p["records"] == 5 and len(p["shards"]) >= 2
    deid = [
        deidentify.handler(
            {"supplier_id": sid, "run_id": rid, "dataset_type": "support-tickets", "shard": i}
        )
        for i in p["shards"]
    ]
    g = gate.handler(
        {
            "supplier_id": sid,
            "run_id": rid,
            "dataset_type": "support-tickets",
            "parse": p,
            "deid": deid,
        }
    )
    assert g["passed"] and g["recall"] == 1.0 and g["leaks"] == 0
    assert control.get_run(sid, rid).status == "gated"
    out = finalize.handler(
        {
            "supplier_id": sid,
            "run_id": rid,
            "dataset_type": "support-tickets",
            "mode": "ready",
            "gate": g,
        }
    )
    assert out["status"] == "prelabeled"

    st = Storage(env)
    clean = [
        r
        for i in p["shards"]
        for r in st.get_jsonl_gz(
            Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "shards", f"{i:05d}.jsonl.gz")
        )
    ]
    blob = json.dumps(clean)
    for original in (
        "Alvarez Ruiz",
        "88231177",
        "12 Main St",
        "512-555-0147",
        "Orion Freight",
        "2026-03-09",
        "Priya Natarajan",
        "priya.n@example.org",
        "4111 1111 1111 1111",
    ):
        assert original not in blob, original
    assert [r["source"] for r in clean] == ["nemotron", "nemotron", "gretel", "gretel", "bitext"]
    assert (
        clean[4]["content"]["messages"][0]["text"] == "I want to cancel order 5"
    )  # no PII, untouched
    # the same person gets the same surrogate in different records
    a = clean[0]["content"]["messages"][0]["text"].split("Ms. ")[1].split(",")[0]
    assert a in clean[1]["content"]["messages"][0]["text"]
    stats = [
        st.get_json(Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "deid", f"{i:05d}.json"))
        for i in p["shards"]
    ]
    assert sum(s["records"] for s in stats) == 5 and any("recall" in s for s in stats)
    run = control.get_run(sid, rid)
    assert run.stats["recall"] == 1.0 and run.stats["records"] == 5
    assert [a["action"] for a in control.list_audit(sid)] == ["run-ready"]
