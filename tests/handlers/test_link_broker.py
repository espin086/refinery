# ruff: noqa: RUF059
import base64
import hashlib
import json
import time

import pytest
import requests

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.core.keys import Zone, dataset_key, object_key
from refinery.handlers import link_broker
from tests.aws import helpers as h

MIB5 = 5 * 1024 * 1024


def call(method, path, body=None, query=None):
    event = {
        "requestContext": {"http": {"method": method}},
        "rawPath": path,
        "rawQueryString": query or "",
        "body": json.dumps(body) if body is not None else "",
        "isBase64Encoded": False,
    }
    r = link_broker.handler(event)
    return r["statusCode"], r["headers"], r["body"]


def jcall(*a, **k):
    code, headers, body = call(*a, **k)
    return code, (json.loads(body) if headers.get("Content-Type") == "application/json" else body)


@pytest.fixture
def up(env, monkeypatch):
    monkeypatch.setenv("REFINERY_PART_SIZE", str(MIB5))
    control = Control(env)
    sid = h.create_supplier(env, control)
    run = h.add_run(control, sid)
    tok = control.create_token("upload", sid, run.run_id, int(time.time()) + 3600, 1, 20 * MIB5)
    return env, control, sid, run.run_id, tok


def put(url, data):
    r = requests.put(url, data=data, timeout=30)
    assert r.status_code == 200, r.text


def test_upload_flow(up):
    env, control, sid, rid, tok = up
    code, headers, html = call("GET", f"/u/{tok}")
    assert code == 200 and "text/html" in headers["Content-Type"] and "<script" in html
    assert "Access-Control-Allow-Origin" in headers and headers["Referrer-Policy"] == "no-referrer"
    code, s = jcall("POST", f"/u/{tok}/start", {"name": "data.jsonl", "size": MIB5 + 10})
    assert code == 200 and s["partSize"] == MIB5
    assert s["key"] == object_key(Zone.QUARANTINE, sid, rid, "upload", "data.jsonl")
    data = b"x" * (MIB5 + 10)
    for n, chunk in ((1, data[:MIB5]), (2, data[MIB5:])):
        code, p = jcall(
            "POST", f"/u/{tok}/part", {"uploadId": s["uploadId"], "key": s["key"], "partNumber": n}
        )
        assert code == 200
        put(p["url"], chunk)
        if n == 1:  # resume: status shows the first part only
            code, st = jcall(
                "GET", f"/u/{tok}/status", query=f"name=data.jsonl&uploadId={s['uploadId']}"
            )
            assert code == 200 and st["parts"] == [{"partNumber": 1, "size": MIB5}]
    code, _ = jcall(
        "POST", f"/u/{tok}/complete", {"uploadId": s["uploadId"], "key": s["key"], "parts": [1, 2]}
    )
    assert code == 200
    sha = hashlib.sha256(data).hexdigest()
    code, _ = jcall(
        "POST",
        f"/u/{tok}/finish",
        {"files": [{"name": "data.jsonl", "bytes": len(data), "sha256": sha}]},
    )
    assert code == 200
    st = Storage(env)
    manifest = st.get_json(
        Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "upload", "manifest.json")
    )
    assert manifest == {"files": [{"name": "data.jsonl", "bytes": len(data), "sha256": sha}]}
    head = st.head(Zone.QUARANTINE, s["key"])
    assert head["ServerSideEncryption"] == "aws:kms"
    assert any(a["action"] == "upload-finished" for a in control.list_audit(sid))
    # one-time link: every route is now dead
    assert call("GET", f"/u/{tok}")[0] == 404
    assert call("POST", f"/u/{tok}/start", {"name": "b", "size": 5})[0] == 404


def test_failures_are_identical(up):
    env, control, sid, rid, tok = up
    code, s = jcall("POST", f"/u/{tok}/start", {"name": "data.jsonl", "size": 100})
    other = control.create_token("upload", sid, rid, int(time.time()) + 3600, 1, 1000)
    dl = control.create_token("download", "buy_x", "shr_x", int(time.time()) + 3600, 1, 0)
    expired = control.create_token("upload", sid, rid, int(time.time()) - 5, 1, 1000)
    bad = [
        call("GET", "/u/" + "A" * 43),  # unknown token
        call("GET", f"/u/{expired}"),  # expired
        call("GET", f"/u/{dl}"),  # wrong direction
        call("GET", "/nothing"),
        call("POST", f"/u/{tok}/start", {"name": "../x", "size": 5}),  # unsafe name
        call("POST", f"/u/{tok}/start", {"name": "manifest.json", "size": 5}),
        call("POST", f"/u/{tok}/start", {"name": "big.bin", "size": 20 * MIB5 + 1}),  # size cap
        call("POST", f"/u/{tok}/start", {"name": "z.bin", "size": 0}),
        call("POST", f"/u/{tok}/start", {"name": "z.bin"}),
        call("POST", f"/u/{tok}/part", {"uploadId": "nope", "key": s["key"], "partNumber": 1}),
        # another token's upload id and key
        call(
            "POST",
            f"/u/{other}/part",
            {"uploadId": s["uploadId"], "key": s["key"], "partNumber": 1},
        ),
        # right upload id, wrong key
        call(
            "POST",
            f"/u/{tok}/part",
            {"uploadId": s["uploadId"], "key": s["key"] + "x", "partNumber": 1},
        ),
        call(
            "POST", f"/u/{tok}/part", {"uploadId": s["uploadId"], "key": s["key"], "partNumber": 0}
        ),
        call("GET", f"/u/{tok}/status", query=f"name=other.jsonl&uploadId={s['uploadId']}"),
        call(
            "POST",
            f"/u/{tok}/finish",
            {"files": [{"name": "data.jsonl", "bytes": 1, "sha256": "0" * 64}]},
        ),
        call("POST", f"/u/{tok}/finish", {"files": []}),
        call("POST", f"/d/{tok}/link", {"name": "x"}),
    ]
    assert {(c, b) for c, _, b in bad} == {(404, '{"error":"not found"}')}
    assert len({tuple(sorted(hd.items())) for _, hd, _ in bad}) == 1
    # a bad JSON body is also the same 404
    event = {
        "requestContext": {"http": {"method": "POST"}},
        "rawPath": f"/u/{tok}/start",
        "body": "{",
    }
    assert link_broker.handler(event)["body"] == '{"error":"not found"}'


def test_options_and_cors(up):
    code, headers, _ = call("OPTIONS", "/u/whatever")
    assert code == 204 and headers["Access-Control-Allow-Methods"].startswith("GET")


def test_base64_body(up):
    env, control, sid, rid, tok = up
    event = {
        "requestContext": {"http": {"method": "POST"}},
        "rawPath": f"/u/{tok}/start",
        "body": base64.b64encode(json.dumps({"name": "a.jsonl", "size": 10}).encode()).decode(),
        "isBase64Encoded": True,
    }
    assert link_broker.handler(event)["statusCode"] == 200


def test_finish_rejects_size_mismatch_and_keeps_token(up):
    env, control, sid, rid, tok = up
    _, s = jcall("POST", f"/u/{tok}/start", {"name": "data.jsonl", "size": 10})
    _, p = jcall(
        "POST", f"/u/{tok}/part", {"uploadId": s["uploadId"], "key": s["key"], "partNumber": 1}
    )
    put(p["url"], b"0123456789")
    jcall("POST", f"/u/{tok}/complete", {"uploadId": s["uploadId"], "key": s["key"], "parts": [1]})
    wrong = {"files": [{"name": "data.jsonl", "bytes": 11, "sha256": "a" * 64}]}
    assert call("POST", f"/u/{tok}/finish", wrong)[0] == 404
    right = {"files": [{"name": "data.jsonl", "bytes": 10, "sha256": "a" * 64}]}
    assert call("POST", f"/u/{tok}/finish", right)[0] == 200


@pytest.fixture
def dl(env):
    control = Control(env)
    st = Storage(env)
    dt, ver = "support-tickets", "2026.11.1"
    st.put_bytes(Zone.DATASETS, dataset_key(dt, ver, "shards", "part-00000.jsonl.gz"), b"DATA")
    st.put_json(
        Zone.DATASETS,
        dataset_key(dt, ver, "manifest.json"),
        {"shards": [{"name": "part-00000.jsonl.gz", "bytes": 4}]},
    )
    st.put_bytes(Zone.DATASETS, dataset_key(dt, ver, "audit.json"), b"internal")
    control.put_buyer("buy_1", "B")
    control.put_license("buy_1", dt, "*", ["training"], None)
    control.put_share(
        {
            "share_id": "shr_1",
            "buyer": "buy_1",
            "dataset_type": dt,
            "version": ver,
            "expires": int(time.time()) + 3600,
            "created": 1,
        }
    )
    tok = control.create_token("download", "buy_1", "shr_1", int(time.time()) + 3600, 100, 0)
    return env, control, tok


def test_download_flow(dl):
    env, control, tok = dl
    assert call("GET", f"/d/{tok}")[0] == 200
    code, files = jcall("GET", f"/d/{tok}/files")
    names = [f["name"] for f in files["files"]]
    assert code == 200 and names[0] == "part-00000.jsonl.gz" and "manifest.json" in names
    assert "audit.json" not in names
    code, link = jcall("POST", f"/d/{tok}/link", {"name": "part-00000.jsonl.gz"})
    assert code == 200 and "part-00000.jsonl.gz" in link["url"]
    assert requests.get(link["url"], timeout=30).content == b"DATA"
    assert jcall("POST", f"/d/{tok}/link", {"name": "audit.json"})[0] == 404
    assert jcall("POST", f"/d/{tok}/link", {"name": "../audit.json"})[0] == 404


def test_download_rechecks_license(dl):
    env, control, tok = dl
    control.put_license("buy_1", "support-tickets", ["2025.01.1"], ["training"], None)
    assert call("GET", f"/d/{tok}/files")[0] == 404
    control.put_license("buy_1", "support-tickets", "*", ["training"], int(time.time()) - 10)
    assert call("GET", f"/d/{tok}/files")[0] == 404
    control.put_license("buy_1", "support-tickets", "*", ["training"], None)
    assert call("GET", f"/d/{tok}/files")[0] == 200
    control.revoke_tokens_for("shr_1")
    assert call("GET", f"/d/{tok}/files")[0] == 404
