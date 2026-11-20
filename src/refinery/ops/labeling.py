"""Human verification of pre-labels with Ground Truth, and merging the answers into the ledger."""

from __future__ import annotations

import gzip
import json
import statistics
import time
from datetime import UTC, datetime
from typing import Any

from refinery.aws import groundtruth
from refinery.core import consolidate as cons
from refinery.core import ledger, sourcing
from refinery.core import publish as publish_core
from refinery.core.keys import Zone, object_key, shard_name
from refinery.dataset_types import registry
from refinery.labeling import verify as verify_mod
from refinery.ops import _data, _guard
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

DONE_JOB = {"Completed"}
STOPPED_JOB = {"Failed", "Stopped"}
_sleep = time.sleep


def _available_tiers(ctx: Context) -> list[str]:
    extra = ctx.settings.extra
    tiers = ["public"]  # the public workteam ARN is derived per region
    if extra.get("private_workteam_arn"):
        tiers.insert(0, "private")
    if extra.get("vendor_workteam_arn"):
        tiers.insert(1 if "private" in tiers else 0, "vendor")
    return [t for t in sourcing.TIERS if t in tiers]


def _already_sent(st: Any, sid: str, rid: str, jobs: list[dict[str, Any]]) -> set[str]:
    """Record ids that an earlier job for this run already put in front of people."""
    seen: set[str] = set()
    for j in jobs:
        key = object_key(Zone.LABELED, sid, rid, "gt", j["job_id"], "manifest.jsonl")
        if not st.exists(Zone.LABELED, key):
            continue
        for line in st.get_bytes(Zone.LABELED, key).decode("utf-8").splitlines():
            if line.strip():
                seen.add(json.loads(line)["record_id"])
    return seen


def verify(
    ctx: Context,
    run_id: str,
    *,
    workforce: str = "auto",
    records: int | None = None,
    audit_fraction: float = 0.02,
    threshold: float = 0.8,
    price_usd: float | str | None = None,
) -> dict[str, Any]:
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    sid = run.supplier_id
    if run.status not in {"prelabeled", "verifying"}:
        raise Refused(
            f"run {run_id} is {run.status}; verification starts once it is prelabeled "
            "(`refinery runs status`)"
        )
    sup = ctl.get_supplier(sid) or {}
    sset = sup.get("sourcing", {})
    effective = workforce if workforce != "auto" else sset.get("workforce", "auto")
    rule = sset.get("rule", "internal-first")
    grant = ctl.active_grant(sid, "training", _guard_today())
    if grant is None:
        raise Refused(f"supplier {sid} has no active grant for `training`")
    plugin = registry.get(run.dataset_type)
    st = _data.storage(ctx)
    earlier = ctl.list_jobs(sid, run_id)
    sent = _already_sent(st, sid, run_id, earlier)
    clean = [r for r in _data.read_clean(st, sid, run_id) if r.record_id not in sent]
    prelabels = _data.read_prelabels(st, sid, run_id)
    if ctx.dry_run:
        vset = verify_mod.build_verification_set(
            clean,
            prelabels,
            grant,
            plugin,
            workforce=effective,
            rule=rule,
            records=records,
            audit_fraction=audit_fraction,
            threshold=threshold,
            available=_available_tiers(ctx),
        )
        return {
            "dry_run": True,
            "tier": vset["tier"],
            "records": len(vset["items"]),
            "reason": vset["reason"],
        }
    try:
        job = verify_mod.start_verification(
            ctx.session,
            ctx.settings,
            sid,
            run_id,
            plugin=plugin,
            clean_records=clean,
            prelabels=prelabels,
            grant=grant,
            workforce=effective,
            rule=rule,
            records=records,
            audit_fraction=audit_fraction,
            threshold=threshold,
            price_usd=price_usd,
            available=_available_tiers(ctx),
        )
    except sourcing.NotAllowed as e:
        raise Refused(str(e)) from None
    except ValueError as e:
        raise Refused(str(e)) from None
    ctl.put_job(
        sid,
        {**job, "run_id": run_id, "consolidated": False, "created": datetime.now(UTC).isoformat()},
    )
    if run.status == "prelabeled":
        ctl.update_run(sid, run_id, status="verifying")
    ctl.audit(
        sid,
        "labeling-started",
        _guard.actor(),
        {"run_id": run_id, "job_id": job["job_id"], "tier": job["tier"], "records": job["records"]},
    )
    return {
        "job_id": job["job_id"],
        "tier": job["tier"],
        "records": job["records"],
        "reason": job["reason"],
        "portal_url": ctx.settings.extra.get("labeling_portal_url"),
    }


def _guard_today() -> Any:
    return datetime.now(UTC).date()


def _describe(ctx: Context, sid: str, job: dict[str, Any]) -> dict[str, Any]:
    return groundtruth.describe(ctx.session, job["job_name"])


def status(ctx: Context, job_id: str) -> dict[str, Any]:
    ctl = _data.control(ctx)
    sid, job = _data.find_job(ctx, job_id, ctl)
    d = _describe(ctx, sid, job)
    if d["status"] != job.get("status"):
        ctl.table.update_item(
            Key={"pk": f"SUP#{sid}", "sk": f"JOB#{job_id}"},
            UpdateExpression="SET #s = :s",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": d["status"]},
        )
    return {
        "job_id": job_id,
        "run_id": job.get("run_id"),
        "tier": job.get("tier"),
        "records": job.get("records"),
        "status": d["status"],
        "counters": d["counters"],
        "failure_reason": d["failure_reason"],
        "consolidated": job.get("consolidated", False),
    }


def wait_job(ctx: Context, job_id: str, timeout_s: int = 86400, poll_s: int = 30) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        s = status(ctx, job_id)
        if s["status"] in DONE_JOB | STOPPED_JOB:
            return s
        if time.monotonic() >= deadline:
            raise TimeoutError(f"labeling job {job_id} is {s['status']} after {timeout_s}s")
        _sleep(poll_s)


def stop_job(ctx: Context, job_id: str) -> dict[str, Any]:
    """Class 1."""
    ctl = _data.control(ctx)
    sid, job = _data.find_job(ctx, job_id, ctl)
    account = _guard.check_account(ctx)
    plan = _guard.make_plan(
        ctx,
        f"label stop {job_id}",
        Level.RECOVERABLE,
        account,
        [
            ("labeling job", f"{job_id} ({job.get('tier')}, {job.get('records')} records)"),
            ("effect", "workers stop receiving tasks; answers so far are kept"),
        ],
    )
    if not _guard.run_guard(ctx, plan):
        return {"dry_run": True, "job_id": job_id}
    ctx.session.client("sagemaker").stop_labeling_job(LabelingJobName=job["job_name"])
    ctl.audit(sid, "labeling-stopped", _guard.actor(), {"job_id": job_id})
    _guard.audit(ctx, plan, "stopped", sid=sid, control=ctl)
    return {"job_id": job_id, "stopping": True}


def _write_judgments(
    st: Any, sid: str, rid: str, job_id: str, judgments: Any, kms: str | None
) -> str:
    key = object_key(Zone.LABELED, sid, rid, "judgments", job_id, "part-00000.jsonl.gz")
    st.put_bytes(Zone.LABELED, key, gzip.compress(ledger.to_lines(judgments).encode("utf-8")), kms)
    return key


def consolidate(ctx: Context, run_id: str) -> dict[str, Any]:
    """Merge model and human judgments into one label per record; write labeled `final/` shards."""
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    sid = run.supplier_id
    if run.status not in {"prelabeled", "verifying", "labeled"}:
        raise Refused(f"run {run_id} is {run.status}; consolidate runs on prelabeled runs")
    plugin = registry.get(run.dataset_type)
    task = plugin.task
    st = _data.storage(ctx)
    sup = ctl.get_supplier(sid) or {}
    kms = sup.get("kms_key_arn")
    waiting = []
    for job in ctl.list_jobs(sid, run_id):
        if job.get("consolidated"):
            continue
        d = _describe(ctx, sid, job)
        if d["status"] in DONE_JOB:
            judged = groundtruth.read_output(
                ctx.session, job["s3_output"], job["job_name"], task, job["tier"], job["job_id"]
            )
            _write_judgments(st, sid, run_id, job["job_id"], judged, kms)
            ctl.table.update_item(
                Key={"pk": f"SUP#{sid}", "sk": f"JOB#{job['job_id']}"},
                UpdateExpression="SET consolidated = :t, #s = :s, judgments = :n",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":t": True, ":s": d["status"], ":n": len(judged)},
            )
        elif d["status"] in STOPPED_JOB:
            ctl.table.update_item(
                Key={"pk": f"SUP#{sid}", "sk": f"JOB#{job['job_id']}"},
                UpdateExpression="SET consolidated = :t, #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":t": True, ":s": d["status"]},
            )
        else:
            waiting.append(job["job_id"])
    if waiting:
        raise Refused(
            f"labeling job(s) still running: {', '.join(waiting)}. Wait (`refinery label status`) "
            "or stop them (`refinery label stop`)."
        )
    clean = _data.read_clean(st, sid, run_id)
    judgments = _data.read_prelabels(st, sid, run_id) + _data.read_human(st, sid, run_id)
    merged = cons.consolidate(judgments, task)
    truth = {
        r.record_id: str((r.labels or {})["truth"][task])
        for r in clean
        if (r.labels or {}).get("truth", {}).get(task)
    }
    tiers = cons.tier_stats(judgments, task, truth or None)
    written = 0
    excluded_pii = 0
    final_rows: dict[int, list[dict[str, Any]]] = {}
    shard_of: dict[int, str] = {}
    # Rebuild the shard layout of the clean zone so final/ mirrors it one to one.
    for key in sorted(st.list_keys(Zone.CLEAN, _data.prefix(Zone.CLEAN, sid, run_id, "shards"))):
        idx = int(key.rsplit("/", 1)[1].split(".")[0])
        shard_of[idx] = key
    for idx, key in sorted(shard_of.items()):
        rows = []
        for raw in st.get_jsonl_gz(Zone.CLEAN, key):
            m = merged.get(raw["record_id"])
            labels = dict(raw.get("labels") or {})
            if m and m["value"] is not None:
                labels["final"] = {task: m["value"]}
                labels["agreement"] = m["agreement"]
                labels["human_votes"] = m["human_votes"]
                labels["pii_flag"] = bool(m["pii_flag"])
                excluded_pii += bool(m["pii_flag"])
            raw["labels"] = labels
            rows.append(raw)
        final_rows[idx] = rows
        st.put_jsonl_gz(
            Zone.LABELED, object_key(Zone.LABELED, sid, run_id, "final", shard_name(idx)), rows, kms
        )
        written += len(rows)
    human = [m for m in merged.values() if m["human_votes"] > 0]
    agreement = statistics.fmean(m["agreement"] for m in human) if human else 1.0
    scored = [(m["value"], truth[rid]) for rid, m in merged.items() if rid in truth and m["value"]]
    accuracy = (
        {"overall": sum(a == b for a, b in scored) / len(scored), "records": len(scored)}
        if scored
        else None
    )
    label_tier = publish_core.label_tier(len(merged), len(human), agreement)
    stats = {
        "tier_stats": tiers,
        "records_labeled": len(merged),
        "human_labeled": len(human),
        "agreement": round(agreement, 4),
        "label_tier": label_tier,
        "excluded_pii": excluded_pii,
        "accuracy": accuracy,
    }
    target = None if run.status == "labeled" else "labeled"
    ctl.update_run(sid, run_id, status=target, stats={"labels": stats})
    ctl.audit(
        sid,
        "labels-consolidated",
        _guard.actor(),
        {"run_id": run_id, "label_tier": label_tier, "human_labeled": len(human)},
    )
    return {"run_id": run_id, "status": "labeled", "records": written, **stats}
