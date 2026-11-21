"""SQS consumer: an upload manifest appeared, so start the pipeline if a grant allows it."""

from __future__ import annotations

import json
import re
from typing import Any

from refinery.aws.clients import client
from refinery.aws.control import Control
from refinery.core import runstate
from refinery.core.ids import is_valid
from refinery.handlers import _common as c

_KEY = re.compile(r"^(sup_[0-9A-Z]{26})/(run_[0-9A-Z]{26})/upload/manifest\.json$")
USE = "training"


def _key_from_body(body: str) -> str | None:
    try:
        msg = json.loads(body)
    except ValueError:
        return None
    detail = msg.get("detail") or msg
    key = (detail.get("object") or {}).get("key")
    if key:
        from urllib.parse import unquote_plus

        return unquote_plus(key)
    return None


def _start_one(body: str, settings: Any, control: Control, sfn: Any) -> dict[str, Any]:
    key = _key_from_body(body)
    m = _KEY.match(key or "")
    if not m or not (is_valid(m[1], "sup") and is_valid(m[2], "run")):
        return {"skipped": "not-a-manifest"}
    sid, rid = m[1], m[2]
    run = control.get_run(sid, rid)
    if run is None:
        c.log("start_run.unknown_run", supplier_id=sid, run_id=rid)
        return {"skipped": "unknown-run", "run_id": rid}
    grant = control.active_grant(sid, USE, c.today())
    if grant is None:
        if runstate.can_move(run.status, "no-grant"):
            control.update_run(sid, rid, status="no-grant")
        control.audit(sid, "run-refused", "start_run", {"run_id": rid, "reason": "no-grant"})
        c.log("start_run.no_grant", supplier_id=sid, run_id=rid)
        return {"skipped": "no-grant", "run_id": rid}
    if runstate.can_move(run.status, "ingested"):
        control.update_run(sid, rid, status="ingested")
    payload = {
        "supplier_id": sid,
        "run_id": rid,
        "dataset_type": run.dataset_type,
        "source": run.source or "upload",
    }
    try:
        sfn.start_execution(
            stateMachineArn=settings.state_machine_arn, name=rid, input=json.dumps(payload)
        )
    except sfn.exceptions.ExecutionAlreadyExists:
        c.log("start_run.already_started", supplier_id=sid, run_id=rid)
        return {"skipped": "already-started", "run_id": rid}
    control.audit(sid, "run-started", "start_run", {"run_id": rid, "grant_id": grant.grant_id})
    c.log("start_run.started", supplier_id=sid, run_id=rid, dataset_type=run.dataset_type)
    return {"started": rid}


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    settings = c.settings()
    control = Control(settings)
    sfn = client("stepfunctions", settings)
    results, failures = [], []
    for rec in event.get("Records", []):
        try:
            results.append(_start_one(rec.get("body", ""), settings, control, sfn))
        except Exception as e:
            c.log("start_run.error", error=type(e).__name__, message_id=rec.get("messageId"))
            failures.append({"itemIdentifier": rec.get("messageId", "")})
    return {"results": results, "batchItemFailures": failures}
