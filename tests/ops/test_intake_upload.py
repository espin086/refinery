"""Intake links and the Python upload client against the real link broker handler.

The broker runs in process behind a plain HTTP adapter; S3, DynamoDB and KMS are moto in server
mode, so the presigned part URLs the client PUTs to are real HTTP too.
"""

import hashlib
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

pytest.importorskip("moto.server")
from moto.server import ThreadedMotoServer

from refinery.aws import tenant
from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.cli.safety import Refused
from refinery.core.keys import Zone, object_key
from refinery.handlers import link_broker
from refinery.ops import intake
from tests.aws import helpers as h
from tests.ops import helpers as oh

MIB = 1024 * 1024


class _Adapter(BaseHTTPRequestHandler):
    """Turns each HTTP request into a Lambda function URL event for link_broker.handler."""

    def _go(self):
        u = urlsplit(self.path)
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length).decode() if length else ""
        event = {
            "requestContext": {"http": {"method": self.command}},
            "rawPath": u.path,
            "rawQueryString": u.query,
            "body": body,
            "isBase64Encoded": False,
        }
        r = link_broker.handler(event)
        data = r["body"].encode()
        self.send_response(r["statusCode"])
        for k, v in r["headers"].items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_OPTIONS = _go  # noqa: N815

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    mp.setenv("AWS_ENDPOINT_URL", f"http://{host}:{port}")
    h.fake_env(mp)
    mp.setenv("REFINERY_PART_SIZE", str(5 * MIB))
    tenant.clear_cache()
    settings = h.make_settings()
    h.create_infra(settings)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Adapter)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    from dataclasses import replace

    settings = replace(settings, extra={"link_broker_url": base + "/"})
    ctl = Control(settings)
    sid = h.create_supplier(settings, ctl)
    yield {"settings": settings, "control": ctl, "sid": sid, "base": base,
           "tmp": tmp_path_factory.mktemp("cfg")}  # fmt: skip
    httpd.shutdown()
    server.stop()
    mp.undo()


@pytest.fixture
def ctx(stack):
    c = oh.make_ctx(stack["tmp"], stack["settings"], assume_yes=True)
    return c


def datafile(tmp_path, size, name="upload.jsonl"):
    f = tmp_path / name
    f.write_bytes(os.urandom(size))
    return f


def test_create_intake_makes_a_run_and_a_one_time_link(ctx, stack):
    res = intake.create_intake(ctx, stack["sid"], "support-tickets", max_gb=1, expires_days=2)
    run = stack["control"].get_run(stack["sid"], res["run_id"])
    assert (
        run.status == "created" and run.source == "upload" and run.dataset_type == "support-tickets"
    )
    assert res["url"] == f"{stack['base']}/u/{res['token']}"
    tok = stack["control"].get_token(res["token"])
    assert tok["direction"] == "upload" and tok["run_id"] == res["run_id"]
    assert tok["uses_left"] == 1 and tok["max_bytes"] == 2**30
    assert [a["action"] for a in stack["control"].list_audit(stack["sid"])][-1] == "intake-created"
    # the page itself is served for this link
    import urllib.request

    with urllib.request.urlopen(res["url"]) as r:  # noqa: S310
        assert r.status == 200 and b"<script" in r.read()


def test_create_intake_validates(ctx, stack):
    with pytest.raises(Refused, match="unknown dataset type"):
        intake.create_intake(ctx, stack["sid"], "nope")
    with pytest.raises(Refused, match="unknown supplier"):
        intake.create_intake(ctx, "sup_00000000000000000000000000", "support-tickets")
    with pytest.raises(Refused, match="positive"):
        intake.create_intake(ctx, stack["sid"], "support-tickets", max_gb=0)
    ctx.dry_run = True
    assert intake.create_intake(ctx, stack["sid"], "support-tickets")["dry_run"]


def test_create_intake_needs_the_link_service(ctx, stack):
    from dataclasses import replace

    ctx._settings = replace(stack["settings"], extra={})
    with pytest.raises(Refused, match="infra up ingestion"):
        intake.create_intake(ctx, stack["sid"], "support-tickets")


def test_upload_via_link_does_what_the_page_does(ctx, stack, tmp_path):
    made = intake.create_intake(ctx, stack["sid"], "support-tickets")
    big = datafile(tmp_path, 11 * MIB, "tickets.jsonl")
    small = datafile(tmp_path, 1234, ".hidden file.jsonl")  # the page sanitizes names the same way
    seen = []
    res = intake.upload_via_link(
        made["url"],
        [big, small],
        part_size=64 * MIB,
        progress=lambda n, a, b: seen.append((n, a, b)),
    )
    assert res["files"] == 2 and res["bytes"] == 11 * MIB + 1234
    assert seen[0][0] == "tickets.jsonl" and seen[-1][1:] == (1234, 1234)
    assert len([s for s in seen if s[0] == "tickets.jsonl"]) == 3  # 5 + 5 + 1 MiB parts
    st = Storage(stack["settings"])
    key = lambda n: object_key(Zone.QUARANTINE, stack["sid"], made["run_id"], "upload", n)  # noqa: E731
    assert st.get_bytes(Zone.QUARANTINE, key("tickets.jsonl")) == big.read_bytes()
    manifest = st.get_json(Zone.QUARANTINE, key("manifest.json"))
    files = {f["name"]: f for f in manifest["files"]}
    assert files["tickets.jsonl"]["sha256"] == hashlib.sha256(big.read_bytes()).hexdigest()
    assert files["tickets.jsonl"]["bytes"] == 11 * MIB
    assert set(files) == {"tickets.jsonl", "_hidden_file.jsonl"}
    assert stack["control"].get_token(made["token"]) is None  # used up
    assert "upload-finished" in [a["action"] for a in stack["control"].list_audit(stack["sid"])]
    # the same link cannot be used twice
    with pytest.raises(intake.UploadError, match="rejected"):
        intake.upload_via_link(made["url"], [small])


def test_part_size_caps_the_clients_chunks(ctx, stack, tmp_path):
    made = intake.create_intake(ctx, stack["sid"], "support-tickets")
    f = datafile(tmp_path, 6 * MIB)
    seen = []
    intake.upload_via_link(
        made["url"], [f], part_size=5 * MIB, progress=lambda n, a, b: seen.append(a)
    )
    assert seen == [5 * MIB, 6 * MIB]


def test_bad_links_and_empty_files_are_rejected(ctx, stack, tmp_path):
    with pytest.raises(intake.UploadError, match="not an upload link"):
        intake.upload_via_link(stack["base"] + "/d/abc", [datafile(tmp_path, 10)])
    bad = f"{stack['base']}/u/{'A' * 43}"
    with pytest.raises(intake.UploadError, match="rejected"):
        intake.upload_via_link(bad, [datafile(tmp_path, 10)])
    empty = tmp_path / "empty.jsonl"
    empty.write_bytes(b"")
    made = intake.create_intake(ctx, stack["sid"], "support-tickets")
    with pytest.raises(intake.UploadError, match="empty"):
        intake.upload_via_link(made["url"], [empty])


def test_a_file_over_the_limit_is_rejected_by_the_broker(ctx, stack, tmp_path):
    made = intake.create_intake(ctx, stack["sid"], "support-tickets", max_gb=1e-9)  # about 1 byte
    with pytest.raises(intake.UploadError, match="rejected"):
        intake.upload_via_link(made["url"], [datafile(tmp_path, 4096)])


def test_revoked_link_stops_working(ctx, stack, tmp_path, monkeypatch):
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    made = intake.create_intake(ctx, stack["sid"], "support-tickets")
    ctx.assume_yes = False
    with pytest.raises(Refused, match="needs confirmation"):
        intake.revoke_intake(ctx, made["run_id"])
    assert stack["control"].get_token(made["token"])  # still valid
    ctx.dry_run = True
    assert intake.revoke_intake(ctx, made["run_id"])["dry_run"]
    assert stack["control"].get_token(made["token"])
    ctx.dry_run, ctx.assume_yes = False, True
    assert intake.revoke_intake(ctx, made["run_id"])["revoked_links"] == 1
    with pytest.raises(intake.UploadError, match="rejected"):
        intake.upload_via_link(made["url"], [datafile(tmp_path, 10)])
    with pytest.raises(Refused, match="unknown run"):
        intake.revoke_intake(ctx, "run_00000000000000000000000000")


def test_ingest_file_is_the_operator_path(ctx, stack, tmp_path):
    f = datafile(tmp_path, 3000, "ops.jsonl")
    res = intake.ingest_file(ctx, f, stack["sid"], "support-tickets")
    st = Storage(stack["settings"])
    assert (
        st.get_bytes(
            Zone.QUARANTINE,
            object_key(Zone.QUARANTINE, stack["sid"], res["run_id"], "upload", "ops.jsonl"),
        )
        == f.read_bytes()
    )
    assert res["files"] == 1
    with pytest.raises(Refused, match="not found"):
        intake.ingest_file(ctx, tmp_path / "nope", stack["sid"], "support-tickets")


def test_a_403_from_the_function_url_is_not_reported_as_a_bad_link(monkeypatch):
    # Issue #20: AWS answered 403 before the handler ran; the client blamed the link.
    import urllib.error

    def forbidden(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", None, None)

    monkeypatch.setattr(intake.urllib.request, "urlopen", forbidden)
    with pytest.raises(intake.UploadError, match="HTTP 403") as e:
        intake._call("POST", "https://example.invalid/u/x/start", {"name": "a", "size": 1})
    assert "rejected" not in str(e.value)
