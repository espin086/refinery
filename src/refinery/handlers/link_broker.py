"""Upload and download link broker (Lambda function URL, payload v2). ADR 0014.

Every failure, including a bad token, a bad body and an unknown route, answers with the same
404 so a caller cannot tell which check failed.
"""

from __future__ import annotations

import base64
import json
import os
import re
from importlib import resources
from typing import Any, cast
from urllib.parse import parse_qs

from refinery.aws.control import Control, is_expired
from refinery.aws.storage import Storage
from refinery.aws.tenant import session_for
from refinery.core.keys import Zone, dataset_key, object_key
from refinery.handlers import _common as c

MIN_PART = 5 * 1024 * 1024
DEFAULT_PART = 64 * 1024 * 1024
_SAFE = re.compile(r"[A-Za-z0-9._=-]{1,200}")
_TOKEN = r"(?P<token>[A-Za-z0-9_-]{20,128})"  # noqa: S105
_ROUTES = [
    ("GET", re.compile(rf"^/u/{_TOKEN}/?$"), "upload_page"),
    ("POST", re.compile(rf"^/u/{_TOKEN}/start$"), "start"),
    ("POST", re.compile(rf"^/u/{_TOKEN}/part$"), "part"),
    ("GET", re.compile(rf"^/u/{_TOKEN}/status$"), "status"),
    ("POST", re.compile(rf"^/u/{_TOKEN}/complete$"), "complete"),
    ("POST", re.compile(rf"^/u/{_TOKEN}/finish$"), "finish"),
    ("GET", re.compile(rf"^/d/{_TOKEN}/?$"), "download_page"),
    ("GET", re.compile(rf"^/d/{_TOKEN}/files$"), "files"),
    ("POST", re.compile(rf"^/d/{_TOKEN}/link$"), "link"),
]
_CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
    "Access-Control-Allow-Headers": "content-type",
    "Access-Control-Max-Age": "600",
}
_HTML_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src *; img-src data:; base-uri 'none'; form-action 'none'"
    ),
}


class NotFoundError(Exception):
    pass


def _resp(status: int, body: str, headers: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {**_CORS, **(headers or {"Content-Type": "application/json"})},
        "body": body,
        "isBase64Encoded": False,
    }


def _json(obj: dict[str, Any]) -> dict[str, Any]:
    return _resp(200, json.dumps(obj))


def _not_found() -> dict[str, Any]:
    return _resp(404, '{"error":"not found"}', {"Content-Type": "application/json"})


def _page(name: str) -> dict[str, Any]:
    html = resources.files("refinery.handlers").joinpath("web", name).read_text("utf-8")
    return _resp(200, html, _HTML_HEADERS)


def _body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        obj = json.loads(raw or "{}")
    except ValueError:
        raise NotFoundError from None
    if not isinstance(obj, dict):
        raise NotFoundError
    return obj


def _query(event: dict[str, Any]) -> dict[str, str]:
    q = event.get("queryStringParameters")
    if q is None:
        q = {k: v[0] for k, v in parse_qs(event.get("rawQueryString") or "").items()}
    return q


def _part_size() -> int:
    return max(MIN_PART, int(os.environ.get("REFINERY_PART_SIZE", DEFAULT_PART)))


def _name(value: Any) -> str:
    if not isinstance(value, str) or not _SAFE.fullmatch(value) or value.startswith("."):
        raise NotFoundError
    if value in {"manifest.json"} or ".." in value:
        raise NotFoundError
    return value


class Broker:
    def __init__(self, event: dict[str, Any]) -> None:
        self.event = event
        self.settings = c.settings()
        self.control = Control(self.settings)

    # -- token helpers -----------------------------------------------------------------------
    def _token(self, raw: str, direction: str) -> dict[str, Any]:
        t = self.control.get_token(raw)
        if t is None or t.get("direction") != direction:
            raise NotFoundError
        return t

    def _upload_storage(self, t: dict[str, Any]) -> Storage:
        return Storage(self.settings, session_for(t["supplier_id"], t["run_id"], self.settings))

    def _tenant_control(self, t: dict[str, Any]) -> Control:
        return c.tenant_control(t["supplier_id"], t["run_id"], self.settings)

    def _kms(self, t: dict[str, Any]) -> str:
        sup = self._tenant_control(t).get_supplier(t["supplier_id"])
        if not sup:
            raise NotFoundError
        return cast(str, sup["kms_key_arn"])

    def _key(self, t: dict[str, Any], name: str) -> str:
        return object_key(Zone.QUARANTINE, t["supplier_id"], t["run_id"], "upload", name)

    def _registered(self, t: dict[str, Any], upload_id: Any, key: Any) -> None:
        if not isinstance(upload_id, str) or t.get("uploads", {}).get(upload_id) != key:
            raise NotFoundError

    # -- upload routes -----------------------------------------------------------------------
    def upload_page(self, raw: str) -> dict[str, Any]:
        self._token(raw, "upload")
        return _page("upload.html")

    def start(self, raw: str) -> dict[str, Any]:
        t = self._token(raw, "upload")
        b = _body(self.event)
        name = _name(b.get("name"))
        size = b.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= t["max_bytes"]:
            raise NotFoundError
        key = self._key(t, name)
        upload_id = self._upload_storage(t).create_multipart(Zone.QUARANTINE, key, self._kms(t))
        self.control.register_upload(raw, upload_id, key)
        return _json({"uploadId": upload_id, "key": key, "partSize": _part_size()})

    def part(self, raw: str) -> dict[str, Any]:
        t = self._token(raw, "upload")
        b = _body(self.event)
        n = b.get("partNumber")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 10000:
            raise NotFoundError
        self._registered(t, b.get("uploadId"), b.get("key"))
        url = self._upload_storage(t).presign_part(Zone.QUARANTINE, b["key"], b["uploadId"], n)
        return _json({"url": url})

    def status(self, raw: str) -> dict[str, Any]:
        t = self._token(raw, "upload")
        q = _query(self.event)
        key = self._key(t, _name(q.get("name")))
        upload_id = q.get("uploadId")
        self._registered(t, upload_id, key)
        parts = self._upload_storage(t).list_parts(Zone.QUARANTINE, key, cast(str, upload_id))
        return _json(
            {
                "key": key,
                "partSize": _part_size(),
                "parts": [{"partNumber": p["PartNumber"], "size": p["Size"]} for p in parts],
            }
        )

    def complete(self, raw: str) -> dict[str, Any]:
        t = self._token(raw, "upload")
        b = _body(self.event)
        self._registered(t, b.get("uploadId"), b.get("key"))
        storage = self._upload_storage(t)
        # ETags come from S3, not from the client, so the page needs no ExposeHeaders.
        parts = storage.list_parts(Zone.QUARANTINE, b["key"], b["uploadId"])
        if not parts:
            raise NotFoundError
        storage.complete_multipart(
            Zone.QUARANTINE,
            b["key"],
            b["uploadId"],
            [{"PartNumber": p["PartNumber"], "ETag": p["ETag"]} for p in parts],
        )
        return _json({"ok": True})

    def finish(self, raw: str) -> dict[str, Any]:
        t = self._token(raw, "upload")
        files = _body(self.event).get("files")
        if not isinstance(files, list) or not files:
            raise NotFoundError
        storage = self._upload_storage(t)
        clean = []
        total = 0
        for f in files:
            if not isinstance(f, dict):
                raise NotFoundError
            name, nbytes, sha = _name(f.get("name")), f.get("bytes"), f.get("sha256")
            if not isinstance(nbytes, int) or not isinstance(sha, str):
                raise NotFoundError
            if not re.fullmatch(r"[0-9a-fA-F]{64}", sha):
                raise NotFoundError
            head = storage.head(Zone.QUARANTINE, self._key(t, name))
            if head is None or head["ContentLength"] != nbytes:
                raise NotFoundError
            total += nbytes
            clean.append({"name": name, "bytes": nbytes, "sha256": sha.lower()})
        if total > t["max_bytes"] or not self.control.consume_token(raw):
            raise NotFoundError
        kms = self._kms(t)
        storage.put_json(
            Zone.QUARANTINE,
            object_key(Zone.QUARANTINE, t["supplier_id"], t["run_id"], "upload", "manifest.json"),
            {"files": clean},
            kms,
        )
        self._tenant_control(t).audit(
            t["supplier_id"],
            "upload-finished",
            "link_broker",
            {"run_id": t["run_id"], "files": len(clean), "bytes": total},
        )
        c.log(
            "link_broker.finish",
            supplier_id=t["supplier_id"],
            run_id=t["run_id"],
            files=len(clean),
            bytes=total,
        )
        return _json({"ok": True})

    # -- download routes ---------------------------------------------------------------------
    def download_page(self, raw: str) -> dict[str, Any]:
        self._token(raw, "download")
        return _page("download.html")

    def _share(self, raw: str) -> tuple[dict[str, Any], str]:
        t = self._token(raw, "download")
        share = self.control.get_share(t["ref_id"])
        if not share or is_expired(share.get("expires")):
            raise NotFoundError
        lic = self.control.get_license(share["buyer"], share["dataset_type"])
        if not lic or is_expired(lic.get("expires")) or not lic.get("uses"):
            raise NotFoundError
        versions = lic.get("versions")
        if versions != "*" and share["version"] not in (versions or []):
            raise NotFoundError
        return share, share["version"]

    def _files(self, share: dict[str, Any]) -> list[dict[str, Any]]:
        storage = Storage(self.settings)
        dt, ver = share["dataset_type"], share["version"]
        manifest = storage.get_json(Zone.DATASETS, dataset_key(dt, ver, "manifest.json"))
        files = []
        for s in manifest.get("shards", []):
            parts = s["name"].split("/") if "/" in s["name"] else ["shards", s["name"]]
            files.append(
                {"name": s["name"], "key": dataset_key(dt, ver, *parts), "bytes": s.get("bytes")}
            )
        for extra in ("manifest.json", "dataset_card.md", "scorecard.json"):
            key = dataset_key(dt, ver, extra)
            head = storage.head(Zone.DATASETS, key)
            if head:
                files.append({"name": extra, "key": key, "bytes": head["ContentLength"]})
        return files

    def files(self, raw: str) -> dict[str, Any]:
        share, _ = self._share(raw)
        return _json(
            {
                "dataset_type": share["dataset_type"],
                "version": share["version"],
                "files": [{"name": f["name"], "bytes": f["bytes"]} for f in self._files(share)],
            }
        )

    def link(self, raw: str) -> dict[str, Any]:
        share, _ = self._share(raw)
        name = _body(self.event).get("name")
        match = [f for f in self._files(share) if f["name"] == name]
        if not match:
            raise NotFoundError
        url = Storage(self.settings).presign_get(
            Zone.DATASETS, match[0]["key"], 900, filename=match[0]["name"].rsplit("/", 1)[-1]
        )
        c.log("link_broker.download_link", share_id=share.get("share_id"), buyer=share["buyer"])
        return _json({"url": url})


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    http = (event.get("requestContext") or {}).get("http") or {}
    method, path = http.get("method", ""), event.get("rawPath", "")
    if method == "OPTIONS":
        return _resp(204, "")
    try:
        for m, rx, name in _ROUTES:
            hit = rx.match(path)
            if m == method and hit:
                return cast(dict[str, Any], getattr(Broker(event), name)(hit["token"]))
    except NotFoundError:
        pass
    except Exception as e:
        c.log("link_broker.error", **c.error_fields(e), route=path.split("/")[1:2])
    return _not_found()
