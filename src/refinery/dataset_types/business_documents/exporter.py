"""Buyer-facing export for business documents."""

from __future__ import annotations

from refinery.core.models import Record
from refinery.dataset_types.business_documents.policy import TASK


def export(record: Record) -> dict:
    final = (record.labels or {}).get("final") or {}
    return {
        "text": record.content["text"],
        "metadata": {
            "record_id": record.record_id,
            "dataset_type": record.dataset_type,
            "label": final.get(TASK),
            "source": record.source,
        },
    }
