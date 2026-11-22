"""Close the pipeline: move the run to its resting status, audit, and notify when held or failed."""

from __future__ import annotations

import json
import os
from typing import Any

from refinery.aws.clients import client
from refinery.aws.control import Control
from refinery.core import runstate
from refinery.handlers import _common as c

_PATH_TO_PRELABELED = ["gated", "clean", "prelabeling", "prelabeled"]


def _walk_to(
    control: Control, sid: str, rid: str, current: str, target: str, stats: dict[str, Any]
) -> str:
    """Step through the status machine one legal move at a time."""
    if current == target:
        control.update_run(sid, rid, stats=stats)
        return current
    if current in _PATH_TO_PRELABELED and target in _PATH_TO_PRELABELED:
        i = _PATH_TO_PRELABELED.index(current)
        steps = _PATH_TO_PRELABELED[i + 1 : _PATH_TO_PRELABELED.index(target) + 1]
    else:
        steps = [target]
    for s in steps:
        control.update_run(sid, rid, status=s, stats=stats if s == steps[-1] else None)
    return target


def _notify(settings: Any, subject: str, payload: dict[str, Any]) -> None:
    arn = os.environ.get("REFINERY_SNS_NOTICE_ARN")
    if not arn:
        return
    client("sns", settings).publish(
        TopicArn=arn, Subject=subject[:100], Message=json.dumps(payload)
    )


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    settings = c.settings()
    sid, rid, dtype = c.ctx_ids(event)
    mode = event.get("mode")
    if mode not in {"held", "ready", "failed"}:
        raise ValueError("mode must be held, ready or failed")
    control = c.tenant_control(sid, rid, settings)
    run = control.get_run(sid, rid)
    if run is None:
        raise LookupError("unknown run")
    gate = event.get("gate") or {}
    final = {"held": "held", "ready": "prelabeled", "failed": "failed"}[mode]
    detail: dict[str, Any] = {"run_id": rid, "mode": mode}
    if mode == "failed":
        err = event.get("error") or {}
        detail["error"] = (
            str(err.get("Error", "unknown"))[:100] if isinstance(err, dict) else "unknown"
        )
    else:
        detail.update({k: gate.get(k) for k in ("passed", "recall", "leaks", "check_set")})
    status = run.status
    if run.status in runstate.TERMINAL and run.status != final:
        c.log("finalize.kept_terminal", supplier_id=sid, run_id=rid, status=run.status, mode=mode)
    elif mode == "ready":
        status = _walk_to(control, sid, rid, run.status, final, {"gate_passed": True})
    elif runstate.can_move(run.status, final) or run.status == final:
        stats = {"held_reason": "recall-or-leak"} if mode == "held" else {"error": detail["error"]}
        status = _walk_to(control, sid, rid, run.status, final, stats)
    control.audit(sid, f"run-{mode}", "finalize", detail)
    if mode in {"held", "failed"}:
        _notify(
            settings, f"refinery run {rid} {mode}", {"run_id": rid, "supplier_id": sid, **detail}
        )
    c.log(
        "finalize.done",
        supplier_id=sid,
        run_id=rid,
        dataset_type=dtype,
        stage="finalize",
        mode=mode,
        status=status,
    )
    return {"run_id": rid, "status": status, "mode": mode}
