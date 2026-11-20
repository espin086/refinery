"""Supplier review: a sample of cleaned records with the scorecard, and the recorded approval."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from refinery.dataset_types import registry
from refinery.ops import _data, _guard
from refinery.ops._guard import Refused
from refinery.ops.context import Context

SAMPLE_SIZE = 50
REVIEWABLE = {"labeled", "approved", "published"}


def _sample(ctx: Context, run: Any) -> tuple[list[dict[str, Any]], bytes]:
    """Fifty cleaned records chosen by hash of record id, so every call returns the same bytes."""
    plugin = registry.get(run.dataset_type)
    clean = _data.read_clean(_data.storage(ctx), run.supplier_id, run.run_id)
    ordered = sorted(clean, key=lambda r: hashlib.sha256(r.record_id.encode()).hexdigest())
    rows = [
        {
            "record_id": r.record_id,
            "source": r.source,
            "texts": plugin.get_texts(r),
            "replaced": (r.deid or {}).get("by_type", {}),
        }
        for r in ordered[:SAMPLE_SIZE]
    ]
    body = "".join(json.dumps(x, sort_keys=True, ensure_ascii=False) + "\n" for x in rows)
    return rows, body.encode("utf-8")


def _scorecard(run: Any) -> dict[str, Any]:
    s = run.stats
    return {
        "run_id": run.run_id,
        "dataset_type": run.dataset_type,
        "records": s.get("records"),
        "recall": s.get("recall"),
        "recall_by_label": s.get("recall_by_label", {}),
        "leaks": s.get("leaks"),
        "check_set": s.get("check_set"),
        "labels": s.get("labels"),
    }


def export(ctx: Context, run_id: str, out_dir: Any) -> dict[str, Any]:
    run = _data.find_run(ctx, run_id)
    if run.status not in REVIEWABLE:
        raise Refused(f"run {run_id} is {run.status}; export after `refinery label consolidate`")
    rows, body = _sample(ctx, run)
    sha = hashlib.sha256(body).hexdigest()
    out = Path(out_dir)
    if ctx.dry_run:
        return {"dry_run": True, "records": len(rows), "sha256": sha}
    out.mkdir(parents=True, exist_ok=True)
    (out / "sample.jsonl").write_bytes(body)
    (out / "scorecard.json").write_text(
        json.dumps(_scorecard(run), indent=2, sort_keys=True, default=str)
    )
    (out / "README.txt").write_text(
        f"Review package for run {run_id}.\n"
        f"sample.jsonl: {len(rows)} cleaned records. Names and other details are "
        "replaced with realistic fakes.\n"
        f"sha256 of sample.jsonl: {sha}\n"
        "scorecard.json: how well personal details were found and how labels were checked.\n"
        "Approval is recorded with this checksum.\n"
    )
    return {
        "out_dir": str(out),
        "records": len(rows),
        "sha256": sha,
        "files": ["sample.jsonl", "scorecard.json", "README.txt"],
    }


def approve(ctx: Context, run_id: str, by: str) -> dict[str, Any]:
    by = (by or "").strip()
    if not by:
        raise Refused("--by must name the person who approved")
    ctl = _data.control(ctx)
    run = _data.find_run(ctx, run_id, ctl)
    if run.status == "approved":
        prev = ctl.get_approval(run.supplier_id, run_id)
        return {
            "run_id": run_id,
            "status": "approved",
            "approved_by": (prev or {}).get("approved_by"),
            "sha256": (prev or {}).get("sha256"),
            "note": "already approved",
        }
    if run.status != "labeled":
        raise Refused(f"run {run_id} is {run.status}; approve after `refinery label consolidate`")
    rows, body = _sample(ctx, run)
    sha = hashlib.sha256(body).hexdigest()
    if ctx.dry_run:
        return {"dry_run": True, "run_id": run_id, "sha256": sha}
    ctl.put_approval(run.supplier_id, run_id, by, sha)
    ctl.update_run(run.supplier_id, run_id, status="approved")
    ctl.audit(
        run.supplier_id,
        "run-approved",
        _guard.actor(),
        {"run_id": run_id, "approved_by": by, "sha256": sha},
    )
    return {
        "run_id": run_id,
        "status": "approved",
        "approved_by": by,
        "sha256": sha,
        "sample_records": len(rows),
    }
