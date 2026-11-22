"""Intake links and uploads: the operator's side and a Python client of the link broker."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from refinery.core.ids import new_id
from refinery.core.models import Run
from refinery.dataset_types import registry
from refinery.ops import _data, _guard, suppliers
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

MIN_PART = 5 * 1024 * 1024
_SAFE = re.compile(r"[^A-Za-z0-9._=-]")


class UploadError(RuntimeError):
    """The link broker (or storage) rejected a call. The broker answers every failure alike."""


def broker_url(ctx: Context) -> str:
    url = _guard.settings_or_refuse(ctx).extra.get("link_broker_url")
    if not url:
        raise Refused("the link service is down: run `refinery infra up ingestion`")
    return str(url).rstrip("/")


def create_intake(
    ctx: Context,
    supplier_id: str,
    dataset_type: str,
    *,
    max_gb: float = 20,
    expires_days: float = 7,
) -> dict[str, Any]:
    """A run in status `created` and a one-time upload link for it."""
    ctl = _data.control(ctx)
    sup = suppliers._require(ctl, supplier_id)
    if sup.get("removal"):
        raise Refused(f"{supplier_id} was removed")
    if dataset_type not in registry.names():
        raise Refused(
            f"unknown dataset type {dataset_type!r}; known: {', '.join(registry.names())}"
        )
    if max_gb <= 0 or expires_days <= 0:
        raise Refused("--max-gb and --expires-days must be positive")
    base = broker_url(ctx)
    if ctx.dry_run:
        return {"dry_run": True, "supplier_id": supplier_id, "dataset_type": dataset_type}
    now = int(time.time())
    run = Run(
        run_id=new_id("run", os.urandom(10), now * 1000),
        supplier_id=supplier_id,
        dataset_type=dataset_type,
        status="created",
        created=datetime.now(UTC),
        source="upload",
    )
    ctl.put_run(run)
    expires = now + int(expires_days * 86400)
    token = ctl.create_token("upload", supplier_id, run.run_id, expires, 1, int(max_gb * 2**30))
    ctl.audit(
        supplier_id,
        "intake-created",
        _guard.actor(),
        {"run_id": run.run_id, "dataset_type": dataset_type, "expires": expires},
    )
    return {
        "run_id": run.run_id,
        "supplier_id": supplier_id,
        "url": f"{base}/u/{token}",
        "token": token,
        "expires": datetime.fromtimestamp(expires, UTC).isoformat(),
    }


def revoke_intake(ctx: Context, run_id: str) -> dict[str, Any]:
    """Class 1."""
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    account = _guard.check_account(ctx)
    plan = _guard.make_plan(
        ctx,
        f"intake revoke {run_id}",
        Level.RECOVERABLE,
        account,
        [("run", f"{run_id} ({run.status})"), ("effect", "its upload link stops working")],
    )
    if not _guard.run_guard(ctx, plan):
        return {"dry_run": True, "run_id": run_id}
    n = ctl.revoke_tokens_for(run_id)
    ctl.audit(run.supplier_id, "intake-revoked", _guard.actor(), {"run_id": run_id, "links": n})
    _guard.audit(ctx, plan, "revoked", sid=run.supplier_id, control=ctl)
    return {"run_id": run_id, "revoked_links": n}


def ingest_file(ctx: Context, file: Path, supplier_id: str, dataset_type: str) -> dict[str, Any]:
    """Operator upload: the same path a supplier takes, through a link made on the spot."""
    path = Path(file)
    if not path.is_file():
        raise Refused(f"file not found: {path}")
    made = create_intake(
        ctx,
        supplier_id,
        dataset_type,
        max_gb=max(1, path.stat().st_size / 2**30 + 1),
        expires_days=1,
    )
    if made.get("dry_run"):
        return made
    res = upload_via_link(made["url"], [path])
    return {"run_id": made["run_id"], "supplier_id": supplier_id, **res}


# -- the link broker client (same calls as handlers/web/upload.html) --------------------------
def _safe_name(name: str) -> str:
    return re.sub(r"^\.+", "_", _SAFE.sub("_", name))[:200]


def _call(
    method: str, url: str, body: dict[str, Any] | None = None, tries: int = 1
) -> dict[str, Any]:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"content-type": "application/json"} if body is not None else {}
    last: Exception | None = None
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
                return cast(dict[str, Any], json.loads(r.read() or b"{}"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                # The link service answers 404 for every refusal, so a caller learns nothing
                # about why. The operator reads the cause in the link-broker log.
                raise UploadError(
                    "the link was rejected (HTTP 404): expired, used or revoked, or the link "
                    "service failed; its log names the cause"
                ) from e
            raise UploadError(
                f"the link service answered HTTP {e.code}; the request did not reach the "
                "link checks (function URL permissions or deployment)"
            ) from e
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            time.sleep(0.5 * (attempt + 1))
    raise UploadError(f"network error talking to the link service: {last}")


def _put(url: str, data: bytes, tries: int = 4) -> None:
    last: Exception | None = None
    for attempt in range(tries):
        req = urllib.request.Request(  # noqa: S310
            url, data=data, method="PUT", headers={"Content-Type": "application/octet-stream"}
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as r:  # noqa: S310
                if 200 <= r.status < 300:
                    return
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
        time.sleep(0.5 * (attempt + 1))
    raise UploadError(f"storing a part failed: {last}")


def upload_via_link(
    url: str,
    files: list[Path],
    part_size: int = 64 * 2**20,
    progress: Callable[[str, int, int], None] | None = None,
) -> dict[str, Any]:
    """Upload files through a one-time link: start, part URLs, PUT parts, complete, finish.

    The finish call carries the whole-file SHA-256 the pipeline checks before parsing.
    """
    parsed = urllib.parse.urlsplit(url)
    m = re.fullmatch(r"(.*)/u/([A-Za-z0-9_-]{20,128})/?", parsed.path)
    if not m:
        raise UploadError("not an upload link (expected .../u/<token>)")
    base = urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, f"{m.group(1)}/u/{m.group(2)}", "", "")
    )
    done = []
    for f in files:
        f = Path(f)
        size = f.stat().st_size
        if size == 0:
            raise UploadError(f"{f.name} is empty; empty files cannot be sent")
        name = _safe_name(f.name)
        s = _call("POST", f"{base}/start", {"name": name, "size": size})
        ps = max(MIN_PART, min(int(s["partSize"]), int(part_size)))
        n = max(1, -(-size // ps))
        sha = hashlib.sha256()
        sent = 0
        with f.open("rb") as fh:
            for i in range(1, n + 1):
                chunk = fh.read(ps)
                sha.update(chunk)
                got = _call(
                    "POST",
                    f"{base}/part",
                    {"uploadId": s["uploadId"], "key": s["key"], "partNumber": i},
                    tries=3,
                )
                _put(got["url"], chunk)
                sent += len(chunk)
                if progress:
                    progress(name, sent, size)
        _call(
            "POST",
            f"{base}/complete",
            {"uploadId": s["uploadId"], "key": s["key"], "parts": list(range(1, n + 1))},
        )
        done.append({"name": name, "bytes": size, "sha256": sha.hexdigest()})
    _call("POST", f"{base}/finish", {"files": done})
    return {"uploaded": done, "files": len(done), "bytes": sum(d["bytes"] for d in done)}
