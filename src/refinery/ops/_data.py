"""Readers for supplier data shared by the labeling, review, dataset and run ops."""

from __future__ import annotations

import gzip
from typing import Any

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.cli.safety import Refused
from refinery.core import ledger
from refinery.core.keys import Zone, object_key
from refinery.core.models import Judgment, Record, Run
from refinery.ops._guard import settings_or_refuse
from refinery.ops.context import Context


def control(ctx: Context) -> Control:
    return Control(settings_or_refuse(ctx), ctx.session)


def storage(ctx: Context) -> Storage:
    return Storage(settings_or_refuse(ctx), ctx.session)


def find_run(ctx: Context, run_id: str, ctl: Control | None = None) -> Run:
    run = (ctl or control(ctx)).find_run(run_id)
    if run is None:
        raise Refused(f"unknown run {run_id}")
    return run


def prefix(zone: Zone, sid: str, rid: str, part: str) -> str:
    return object_key(zone, sid, rid, part) + "/"


def read_records(st: Storage, zone: Zone, sid: str, rid: str, part: str) -> list[Record]:
    out: list[Record] = []
    for key in sorted(st.list_keys(zone, prefix(zone, sid, rid, part))):
        if key.endswith(".jsonl.gz"):
            out.extend(Record(**r) for r in st.get_jsonl_gz(zone, key))
    return out


def read_clean(st: Storage, sid: str, rid: str) -> list[Record]:
    return read_records(st, Zone.CLEAN, sid, rid, "shards")


def read_ledger(st: Storage, sid: str, rid: str, part: str) -> list[Judgment]:
    """All ledger lines under labeled/<sid>/<rid>/<part>/ (prelabel or judgments)."""
    out: list[Judgment] = []
    for key in sorted(st.list_keys(Zone.LABELED, prefix(Zone.LABELED, sid, rid, part))):
        if key.endswith(".gz"):
            text = gzip.decompress(st.get_bytes(Zone.LABELED, key)).decode("utf-8")
            out.extend(ledger.from_lines(text))
    return out


def read_prelabels(st: Storage, sid: str, rid: str) -> list[Judgment]:
    return read_ledger(st, sid, rid, "prelabel")


def read_human(st: Storage, sid: str, rid: str) -> list[Judgment]:
    return read_ledger(st, sid, rid, "judgments")


def find_job(ctx: Context, job_id: str, ctl: Control | None = None) -> tuple[str, dict[str, Any]]:
    ctl = ctl or control(ctx)
    for sup in ctl.list_suppliers():
        job = ctl.get_job(sup["supplier_id"], job_id)
        if job:
            return sup["supplier_id"], job
    raise Refused(f"unknown labeling job {job_id}")
