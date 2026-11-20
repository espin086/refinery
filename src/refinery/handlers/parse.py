"""Parse the supplier's upload into canonical quarantine shards (and ground truth when present)."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
from collections.abc import Iterator
from typing import Any, cast

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.aws.tenant import session_for
from refinery.core import sharding, sizing
from refinery.core.keys import Zone, object_key, shard_name
from refinery.core.models import Span
from refinery.dataset_types import registry
from refinery.dataset_types.registry import ParseContext
from refinery.handlers import _common as c

USE = "training"
MAX_FILE_BYTES = 20 * 1024**3
MAX_RATIO = 50
RATIO_FLOOR = 1024 * 1024  # a gzip bomb is only refused above this many decompressed bytes
DEFAULT_RATE_CPS = 10_000


class IntegrityError(Exception):
    pass


class _HashingReader:
    """File-like wrapper that counts and hashes the bytes as they are read."""

    def __init__(self, body: Any) -> None:
        self.body, self.sha, self.n = body, hashlib.sha256(), 0

    def read(self, size: int = -1) -> bytes:
        data: bytes = self.body.read(size) if size and size > 0 else self.body.read()
        self.sha.update(data)
        self.n += len(data)
        return data


def _lines(reader: _HashingReader, gz: bool, size: int, max_ratio: int) -> Iterator[bytes]:
    if gz:
        total = 0
        for line in gzip.GzipFile(fileobj=cast(Any, reader)):
            total += len(line)
            if total > RATIO_FLOOR and total > max_ratio * max(size, 1):
                raise IntegrityError("expansion-ratio")
            yield line
        return
    buf = b""
    while chunk := reader.read(1 << 20):
        buf += chunk
        *lines, buf = buf.split(b"\n")
        yield from lines
    if buf:
        yield buf


def _records(
    storage: Any,
    sid: str,
    rid: str,
    files: Any,
    dt: Any,
    grant: Any,
    source: Any,
    limits: Any,
    counters: Any,
) -> Iterator[tuple[dict[str, Any], list[Span]]]:
    max_bytes, max_ratio = limits
    index = 0
    for f in files:
        key = object_key(Zone.QUARANTINE, sid, rid, "upload", f["name"])
        head = storage.head(Zone.QUARANTINE, key)
        if head is None or head["ContentLength"] != f["bytes"]:
            raise IntegrityError("size")
        if f["bytes"] > max_bytes:
            raise IntegrityError("too-large")
        reader = _HashingReader(storage.open_stream(Zone.QUARANTINE, key))
        for raw in _lines(reader, f["name"].endswith(".gz"), f["bytes"], max_ratio):
            if not raw.strip():
                continue
            row = json.loads(raw)
            if not isinstance(row, dict):
                raise ValueError("line is not an object")
            src = row.pop("_source", "upload")
            parser = dt.parsers.get(src)
            if parser is None:
                raise ValueError("unknown source")
            ctx = ParseContext(sid, rid, grant.grant_id, list(grant.uses), src, index)
            rec, spans = parser(row, ctx)
            index += 1
            counters["records"] += 1
            counters["chars"] += sum(len(t) for t in dt.get_texts(rec))
            yield rec.model_dump(mode="json"), spans
        while reader.read(1 << 20):  # drain so the hash covers the whole object
            pass
        if reader.n != f["bytes"] or reader.sha.hexdigest() != str(f["sha256"]).lower():
            raise IntegrityError("sha256")


def _fail_integrity(control: Any, storage: Any, sid: str, rid: str, reason: str) -> dict[str, Any]:
    for part in ("shards", "truth"):
        prefix = object_key(Zone.QUARANTINE, sid, rid, part) + "/"
        storage.delete_prefix(Zone.QUARANTINE, prefix)
    control.update_run(sid, rid, status="integrity-failed", stats={"integrity": reason})
    control.audit(sid, "integrity-failed", "parse", {"run_id": rid, "reason": reason})
    c.log("parse.integrity_failed", supplier_id=sid, run_id=rid, reason=reason)
    return {"ok": False, "reason": reason, "shards": [], "records": 0, "chars": 0}


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    t0 = time.time()
    settings = c.settings()
    sid, rid, dtype = c.ctx_ids(event)
    control = Control(settings)
    grant = control.active_grant(sid, USE, c.today())
    if grant is None:
        run = control.get_run(sid, rid)
        if run and run.status not in {"no-grant", "failed"}:
            control.update_run(sid, rid, status="no-grant")
        control.audit(sid, "run-refused", "parse", {"run_id": rid, "reason": "no-grant"})
        c.log("parse.no_grant", supplier_id=sid, run_id=rid)
        return {"ok": False, "reason": "no-grant", "shards": [], "records": 0, "chars": 0}
    dt = registry.get(dtype)
    sup = control.get_supplier(sid)
    kms = sup["kms_key_arn"] if sup else None
    storage = Storage(settings, session_for(sid, rid, settings))
    run = control.get_run(sid, rid)
    if run and run.status != "parsing":
        control.update_run(sid, rid, status="parsing")
    limits = (
        int(os.environ.get("REFINERY_MAX_FILE_BYTES", MAX_FILE_BYTES)),
        int(os.environ.get("REFINERY_MAX_GZIP_RATIO", MAX_RATIO)),
    )
    shard_size = int(
        os.environ.get("REFINERY_SHARD_BYTES")
        or sizing.shard_bytes(float(os.environ.get("REFINERY_RATE_CPS", DEFAULT_RATE_CPS)))
    )
    source = event.get("source") or "upload"
    counters = {"records": 0, "chars": 0}
    truth_by_id: dict[str, list[Span]] = {}
    shards = 0
    try:
        manifest = storage.get_json(
            Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "upload", "manifest.json")
        )

        def items() -> Iterator[dict[str, Any]]:
            for rec, spans in _records(
                storage, sid, rid, manifest["files"], dt, grant, source, limits, counters
            ):
                if spans:
                    truth_by_id[rec["record_id"]] = spans
                yield rec

        for chunk in sharding.shard(items(), shard_size):
            name = shard_name(shards)
            storage.put_jsonl_gz(
                Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "shards", name), chunk, kms
            )
            truth = [
                {
                    "record_id": r["record_id"],
                    "spans": [s.model_dump() for s in truth_by_id.pop(r["record_id"])],
                }
                for r in chunk
                if r["record_id"] in truth_by_id
            ]
            if truth:
                key = object_key(Zone.QUARANTINE, sid, rid, "truth", name)
                storage.put_jsonl_gz(Zone.QUARANTINE, key, truth, kms)
            shards += 1
    except IntegrityError as e:
        return _fail_integrity(control, storage, sid, rid, str(e))
    except Exception as e:
        c.log("parse.error", supplier_id=sid, run_id=rid, error=type(e).__name__)
        c.emf("parse", dtype, errors=1)
        raise
    secs = time.time() - t0
    control.update_run(
        sid,
        rid,
        status="deidentifying",
        stats={"records": counters["records"], "chars": counters["chars"], "shards": shards},
    )
    c.log(
        "parse.done",
        supplier_id=sid,
        run_id=rid,
        dataset_type=dtype,
        stage="parse",
        shards=shards,
        records=counters["records"],
        chars=counters["chars"],
        seconds=round(secs, 3),
    )
    c.emf("parse", dtype, records=counters["records"], chars=counters["chars"], seconds=secs)
    return {"ok": True, "shards": list(range(shards)), **counters}
