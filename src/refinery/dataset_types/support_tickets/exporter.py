"""Buyer-facing export shape. Never includes truth spans or de-identification internals."""

from __future__ import annotations

from typing import Any

from refinery.core.models import Record
from refinery.dataset_types.support_tickets.policy import TASK

_ROLE = {"customer": "user", "agent": "assistant"}


def export(record: Record) -> dict[str, Any]:
    """Chat-style row. The label is `record.labels["final"][task]` when consolidated."""
    final = (record.labels or {}).get("final") or {}
    return {
        "messages": [
            {"role": _ROLE.get(m["role"], "user"), "content": m["text"]}
            for m in record.content["messages"]
        ],
        "metadata": {
            "record_id": record.record_id,
            "dataset_type": record.dataset_type,
            "label": final.get(TASK),
            "source": record.source,
        },
    }
