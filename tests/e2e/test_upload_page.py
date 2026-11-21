"""Drive the real upload page in Chromium against moto server mode (S3, DynamoDB, KMS, STS)."""

import hashlib
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import boto3
import pytest

pytestmark = pytest.mark.browser

sync_api = pytest.importorskip("playwright.sync_api")
moto_server = pytest.importorskip("moto.server")

from refinery.aws import tenant  # noqa: E402
from refinery.aws.control import Control  # noqa: E402
from refinery.aws.storage import Storage  # noqa: E402
from refinery.core.keys import Zone, object_key  # noqa: E402
from refinery.handlers import link_broker  # noqa: E402
from tests.aws import helpers as h  # noqa: E402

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
def stack():
    mp = pytest.MonkeyPatch()
    server = moto_server.ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    endpoint = f"http://{host}:{port}"
    mp.setenv("AWS_ENDPOINT_URL", endpoint)
    h.fake_env(mp)
    mp.setenv("REFINERY_PART_SIZE", str(5 * MIB))
    tenant.clear_cache()
    settings = h.make_settings()
    h.create_infra(settings)
    for b in settings.buckets.values():  # the page PUTs straight to S3 from another origin
        boto3.client("s3", region_name=h.REGION).put_bucket_cors(
            Bucket=b,
            CORSConfiguration={
                "CORSRules": [
                    {"AllowedMethods": ["PUT"], "AllowedOrigins": ["*"], "AllowedHeaders": ["*"]}
                ]
            },
        )
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Adapter)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    control = Control(settings)
    yield {
        "settings": settings,
        "control": control,
        "base": f"http://127.0.0.1:{httpd.server_port}",
    }
    httpd.shutdown()
    server.stop()
    mp.undo()


@pytest.fixture
def link(stack):
    control = stack["control"]
    sid = h.create_supplier(stack["settings"], control)
    run = h.add_run(control, sid)
    tok = control.create_token("upload", sid, run.run_id, int(time.time()) + 3600, 1, 1024 * MIB)
    return {**stack, "sid": sid, "rid": run.run_id, "url": f"{stack['base']}/u/{tok}", "token": tok}


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def datafile(tmp_path):
    f = tmp_path / "data.jsonl"
    f.write_bytes(os.urandom(12 * MIB))
    return f


def _manifest(link):
    st = Storage(link["settings"])
    return st.get_json(
        Zone.QUARANTINE,
        object_key(Zone.QUARANTINE, link["sid"], link["rid"], "upload", "manifest.json"),
    )


def test_upload_12mb_file(browser, link, datafile):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(link["url"])
    page.set_input_files("#picker", str(datafile))
    page.click("#start")
    page.wait_for_selector("#banner.ok", timeout=60_000)
    assert not errors
    want = hashlib.sha256(datafile.read_bytes()).hexdigest()
    m = _manifest(link)
    assert m == {"files": [{"name": "data.jsonl", "bytes": 12 * MIB, "sha256": want}]}
    st = Storage(link["settings"])
    key = object_key(Zone.QUARANTINE, link["sid"], link["rid"], "upload", "data.jsonl")
    assert st.get_bytes(Zone.QUARANTINE, key) == datafile.read_bytes()
    # the link is single use
    assert page.evaluate("fetch(location.pathname).then(r => r.status)") == 404


def test_browser_sha256_matches_known_vectors(browser, link):
    page = browser.new_page()
    page.goto(link["url"])
    for payload in (b"", b"abc", b"a" * 55, b"a" * 56, b"a" * 64, b"a" * 1000, os.urandom(70_001)):
        got = page.evaluate(
            """async (arr) => { const s = new window.__Sha256(); const b = new Uint8Array(arr);
               s.update(b.subarray(0, 7)); s.update(b.subarray(7)); return s.hex(); }""",
            list(payload),
        )
        assert got == hashlib.sha256(payload).hexdigest(), len(payload)


def test_resume_after_failed_part_and_reload(browser, link, datafile):
    page = browser.new_page()
    blocked = {"on": True}

    def maybe_block(route):
        if blocked["on"] and "partNumber=3" in route.request.url:
            route.abort()
        else:
            route.continue_()

    page.route(re.compile(r".*uploadId=.*"), maybe_block)
    page.goto(link["url"])
    page.set_input_files("#picker", str(datafile))
    page.click("#start")
    page.wait_for_selector("#banner.bad", timeout=60_000)
    assert page.evaluate("Object.keys(localStorage).some(k => k.startsWith('refinery:'))")

    # Reload the page, hand it the same file, and watch which parts and routes it uses.
    blocked["on"] = False
    puts, status_calls = [], []
    page.on("request", lambda r: puts.append(r.url) if r.method == "PUT" else None)
    page.on("request", lambda r: status_calls.append(r.url) if "/status" in r.url else None)
    page.reload()
    page.set_input_files("#picker", str(datafile))
    page.click("#start")
    page.wait_for_selector("#banner.ok", timeout=60_000)
    assert status_calls, "resume must ask /status"
    assert len(puts) == 1 and "partNumber=3" in puts[0], puts  # only the missing part is re-sent
    want = hashlib.sha256(datafile.read_bytes()).hexdigest()
    assert _manifest(link)["files"][0]["sha256"] == want
    key = object_key(Zone.QUARANTINE, link["sid"], link["rid"], "upload", "data.jsonl")
    assert Storage(link["settings"]).get_bytes(Zone.QUARANTINE, key) == datafile.read_bytes()
    _ = json
