"""Runs: list, follow, start or restart the pipeline for an upload."""

from __future__ import annotations

import json
import time
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from refinery.core.keys import Zone, object_key
from refinery.ops import _data, _guard
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

DEFAULT_CONCURRENCY = 20
RESTARTABLE = frozenset({"created", "ingested", "held", "failed", "no-grant"})
# Statuses whose derived data (clean shards, pre-labels) a restart would replace.
HAS_DERIVED = frozenset(
    {"held", "failed", "no-grant", "gated", "clean", "prelabeling", "prelabeled"}
)
LABELED_STATES = frozenset({"prelabeled", "verifying", "labeled", "approved", "published"})
_sleep = time.sleep


def list_runs(ctx: Context, supplier_id: str | None = None) -> dict[str, Any]:
    ctl = _data.control(ctx)
    rows = [
        {
            "run_id": r.run_id,
            "supplier_id": r.supplier_id,
            "dataset_type": r.dataset_type,
            "status": r.status,
            "records": r.stats.get("records", ""),
            "created": r.created.isoformat(timespec="seconds"),
        }
        for r in ctl.list_runs(supplier_id)
    ]
    return {"runs": rows}


def _deid_progress(st: Any, sid: str, rid: str) -> dict[str, Any]:
    keys = [
        k
        for k in st.list_keys(Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "deid") + "/")
        if k.endswith(".json")
    ]
    chars = secs = 0.0
    for k in keys:
        s = st.get_json(Zone.CLEAN, k)
        chars += s.get("chars", 0)
        secs += s.get("seconds", 0)
    return {"done": len(keys), "chars": int(chars), "seconds": secs}


def _mean_confidence(st: Any, sid: str, rid: str) -> float | None:
    conf = [j.confidence for j in _data.read_prelabels(st, sid, rid) if j.confidence is not None]
    return round(sum(conf) / len(conf), 4) if conf else None


def _execution(ctx: Context, sid: str, rid: str) -> dict[str, Any] | None:
    arn = ctx.settings.state_machine_arn
    if not arn:
        return None
    try:
        sfn = ctx.session.client("stepfunctions", region_name=ctx.settings.region)
        for e in sfn.list_executions(stateMachineArn=arn, maxResults=100).get("executions", []):
            if e["name"].startswith(rid):
                return {"name": e["name"], "status": e["status"]}
    except (ClientError, BotoCoreError):
        return None
    return None


def status(ctx: Context, run_id: str) -> dict[str, Any]:
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    st = _data.storage(ctx)
    sid = run.supplier_id
    stats = dict(run.stats)
    total = int(stats.get("shards", 0) or 0)
    prog = _deid_progress(st, sid, run_id)
    rate = prog["chars"] / prog["seconds"] if prog["seconds"] else None
    remaining = max(0, total - prog["done"])
    eta = None
    if rate and remaining and prog["done"]:
        per_shard = prog["seconds"] / prog["done"]
        eta = round(remaining * per_shard / min(remaining, DEFAULT_CONCURRENCY))
    out = {
        "run_id": run_id,
        "supplier_id": sid,
        "dataset_type": run.dataset_type,
        "status": run.status,
        "shards": total,
        "shards_done": prog["done"],
        "records": stats.get("records"),
        "chars": stats.get("chars"),
        "chars_per_second": round(rate, 1) if rate else None,
        "eta_seconds": eta,
        "recall": stats.get("recall"),
        "recall_by_label": stats.get("recall_by_label", {}),
        "leaks": stats.get("leaks"),
        "check_set": stats.get("check_set"),
        "gate_passed": stats.get("gate_passed"),
        "mean_confidence": _mean_confidence(st, sid, run_id)
        if run.status in LABELED_STATES
        else None,
        "labels": stats.get("labels"),
        "jobs": [
            {
                "job_id": j["job_id"],
                "tier": j.get("tier"),
                "status": j.get("status"),
                "records": j.get("records"),
            }
            for j in ctl.list_jobs(sid, run_id)
        ],
        "execution": _execution(ctx, sid, run_id),
    }
    if run.status in {"held", "failed", "integrity-failed", "no-grant"}:
        out["reason"] = stats.get("held_reason") or stats.get("error") or stats.get("integrity")
    return out


def wait(
    ctx: Context, run_id: str, until: tuple[str, ...], timeout_s: int = 3600, poll_s: int = 15
) -> dict[str, Any]:
    """Poll until the run reaches one of `until`; a stop state ends the wait too (check status)."""
    stop = {"failed", "no-grant", "integrity-failed", "held"}
    deadline = time.monotonic() + timeout_s
    while True:
        s = status(ctx, run_id)
        if s["status"] in until or s["status"] in stop:
            return s
        if time.monotonic() >= deadline:
            raise TimeoutError(f"run {run_id} is {s['status']} after {timeout_s}s")
        _sleep(poll_s)


def start(ctx: Context, run_id: str, from_step: str = "parse") -> dict[str, Any]:
    """Run the pipeline again for an upload. Replaces derived data, so it asks first."""
    if from_step != "parse":
        raise Refused("only `--from parse` is supported: the pipeline always starts at parsing")
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    sid = run.supplier_id
    if run.status not in RESTARTABLE:
        raise Refused(
            f"run {run_id} is {run.status}; only runs that are "
            f"{', '.join(sorted(RESTARTABLE))} restart"
        )
    st = _data.storage(ctx)
    manifest = object_key(Zone.QUARANTINE, sid, run_id, "upload", "manifest.json")
    if not st.exists(Zone.QUARANTINE, manifest):
        raise Refused(f"run {run_id} has no finished upload yet")
    settings = ctx.settings
    if not settings.state_machine_arn:
        raise Refused("the pipeline is down: run `refinery infra up ingestion`")
    derived = [(Zone.CLEAN, "shards"), (Zone.CLEAN, "deid"), (Zone.LABELED, "prelabel")]
    if run.status in HAS_DERIVED:
        account = _guard.check_account(ctx)
        plan = _guard.make_plan(
            ctx,
            f"runs start {run_id}",
            Level.RECOVERABLE,
            account,
            [
                ("run", f"{run_id} ({run.status})"),
                (
                    "replaced",
                    "clean shards, de-identification stats and pre-labels "
                    "(rebuilt by the pipeline)",
                ),
                ("kept", "the supplier's upload and any human labels"),
            ],
        )
        if not _guard.run_guard(ctx, plan):
            return {"dry_run": True, "run_id": run_id}
        for zone, part in derived:
            st.delete_prefix(zone, object_key(zone, sid, run_id, part) + "/")
        _guard.audit(ctx, plan, "restarted", sid=sid, control=ctl)
    elif ctx.dry_run:
        return {"dry_run": True, "run_id": run_id}
    if run.status != "ingested":
        # The status machine has no path back from held/failed; an operator restart resets it.
        ctl.table.update_item(
            Key={"pk": f"SUP#{sid}", "sk": f"RUN#{run_id}"},
            UpdateExpression="SET #s = :n",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":n": "ingested"},
        )
    name = f"{run_id}-r{int(time.time()):x}"
    payload = {
        "supplier_id": sid,
        "run_id": run_id,
        "dataset_type": run.dataset_type,
        "source": run.source or "upload",
    }
    sfn = ctx.session.client("stepfunctions", region_name=settings.region)
    arn = sfn.start_execution(
        stateMachineArn=settings.state_machine_arn, name=name, input=json.dumps(payload)
    )["executionArn"]
    ctl.audit(sid, "run-restarted", _guard.actor(), {"run_id": run_id, "execution": name})
    return {"run_id": run_id, "execution": name, "execution_arn": arn, "status": "ingested"}
