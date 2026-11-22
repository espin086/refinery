"""Recall gate and leak search over a run's clean shards."""

from __future__ import annotations

import random
import re
from typing import Any

from refinery.aws.storage import Storage
from refinery.aws.tenant import session_for
from refinery.core import recall, runstate
from refinery.core.keys import Zone, object_key
from refinery.core.models import Record
from refinery.dataset_types import registry
from refinery.handlers import _common as c

SAMPLE = 2000
_BAD_STATES = {"integrity-failed", "no-grant", "failed"}


def _canon(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _prefix(zone: Zone, sid: str, rid: str, part: str) -> str:
    return object_key(zone, sid, rid, part) + "/"


def collect_originals(storage: Storage, sid: str, rid: str, dt: Any) -> list[str]:
    """Original strings of the ground-truth spans that count (attribute labels are skipped)."""
    out: list[str] = []
    for key in sorted(
        storage.list_keys(Zone.QUARANTINE, _prefix(Zone.QUARANTINE, sid, rid, "truth"))
    ):
        name = key.rsplit("/", 1)[1]
        truth = storage.get_jsonl_gz(Zone.QUARANTINE, key)
        recs = {
            r["record_id"]: r
            for r in storage.get_jsonl_gz(
                Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "shards", name)
            )
        }
        for t in truth:
            texts = dt.get_texts(Record(**recs[t["record_id"]]))
            if not texts:
                continue
            for s in t["spans"]:
                if s["label"] in recall.DEFAULT_IGNORE:
                    continue
                out.append(texts[0][s["start"] : s["end"]])
    return out


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    settings = c.settings()
    sid, rid, dtype = c.ctx_ids(event)
    control = c.tenant_control(sid, rid, settings)
    run = control.get_run(sid, rid)
    if run is not None and run.status in _BAD_STATES:
        c.log("gate.refused", supplier_id=sid, run_id=rid, status=run.status)
        return {
            "passed": False,
            "recall": None,
            "leaks": 0,
            "check_set": "none",
            "reason": run.status,
        }
    dt = registry.get(dtype)
    storage = Storage(settings, session_for(sid, rid, settings))
    deid_keys = sorted(storage.list_keys(Zone.CLEAN, _prefix(Zone.CLEAN, sid, rid, "deid")))
    scores = []
    for k in deid_keys:
        st = storage.get_json(Zone.CLEAN, k)
        if "recall" in st:
            scores.append(st["recall"])
    has_truth = bool(
        storage.list_keys(Zone.QUARANTINE, _prefix(Zone.QUARANTINE, sid, rid, "truth"))
    )
    if scores:
        summary = recall.combine(scores)
        rc = summary["recall"]
        gate_ok = recall.gate(summary, settings.recall_threshold)
    else:
        summary, rc, gate_ok = None, None, True
    leaks = 0
    check_set = "none"
    if has_truth:
        check_set = "ground-truth"
        originals = collect_originals(storage, sid, rid, dt)
        originals = list(dict.fromkeys(_canon(o) for o in originals if len(_canon(o)) >= 4))
        if len(originals) > SAMPLE:
            originals = random.Random(rid).sample(originals, SAMPLE)  # noqa: S311
        leaked: set[str] = set()
        for k in sorted(storage.list_keys(Zone.CLEAN, _prefix(Zone.CLEAN, sid, rid, "shards"))):
            blob = "\n".join(
                _canon(t)
                for r in storage.get_jsonl_gz(Zone.CLEAN, k)
                for t in dt.get_texts(Record(**r))
            )
            leaked |= {o for o in originals if o in blob}
        leaks = len(leaked)
    meets_bar = bool(gate_ok and leaks == 0)
    # "record" (the default): the measurement is kept on the run and never holds it. Real
    # supplier data has no answer key, so a hold would rest on nothing; the bar was set on the
    # labeled PoC sets instead (docs/reports/2026-11-22-pii-redaction-methodology.md).
    # "enforce": a run below the bar, or with a leaked value, is held.
    passed = meets_bar if settings.recall_gate == "enforce" else True
    stats = {
        "recall": rc,
        "leaks": leaks,
        "check_set": check_set,
        "recall_by_label": (summary or {}).get("by_label", {}),
        "gate_passed": passed,
        "gate_mode": settings.recall_gate,
        "meets_recall_bar": meets_bar if check_set != "none" or scores else None,
    }
    if run is not None:
        status = "gated" if runstate.can_move(run.status, "gated") else None
        control.update_run(sid, rid, status=status, stats=stats)
    c.log(
        "gate.done",
        supplier_id=sid,
        run_id=rid,
        dataset_type=dtype,
        stage="gate",
        passed=passed,
        recall=rc,
        leaks=leaks,
        check_set=check_set,
    )
    c.emf("gate", dtype, errors=0 if passed else 1)
    return {"passed": passed, "recall": rc, "leaks": leaks, "check_set": check_set}
