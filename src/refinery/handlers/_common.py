"""Shared handler plumbing: structured logs without record text, EMF metrics, id checks."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import UTC, date, datetime
from typing import Any

from refinery.config import Settings
from refinery.core.ids import is_valid

# Keys that could carry record content. Logging them is a bug; they are dropped.
_BLOCKED = frozenset({"text", "texts", "content", "body", "record", "records_data", "message"})
_LOG = logging.getLogger("refinery")


def settings() -> Settings:
    return Settings.from_env()


def today() -> date:
    return datetime.now(UTC).date()


def log(event: str, **fields: Any) -> None:
    """One JSON line. Ids, counts, durations and error classes only."""
    safe = {k: v for k, v in fields.items() if k not in _BLOCKED}
    line = json.dumps({"event": event, "ts": time.time(), **safe}, default=str)
    if not _LOG.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("%(message)s"))
        _LOG.addHandler(h)
        _LOG.setLevel(os.environ.get("REFINERY_LOG_LEVEL", "INFO"))
        _LOG.propagate = False
    _LOG.info(line)


def emf(
    stage: str,
    dataset_type: str,
    *,
    records: int = 0,
    chars: int = 0,
    seconds: float = 0.0,
    errors: int = 0,
) -> None:
    """CloudWatch Embedded Metric Format line; dimensions are stage and dataset_type only."""
    doc = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": "Refinery",
                    "Dimensions": [["stage", "dataset_type"]],
                    "Metrics": [
                        {"Name": "Records", "Unit": "Count"},
                        {"Name": "Chars", "Unit": "Count"},
                        {"Name": "Seconds", "Unit": "Seconds"},
                        {"Name": "Errors", "Unit": "Count"},
                    ],
                }
            ],
        },
        "stage": stage,
        "dataset_type": dataset_type,
        "Records": records,
        "Chars": chars,
        "Seconds": round(seconds, 3),
        "Errors": errors,
    }
    sys.stdout.write(json.dumps(doc) + "\n")
    sys.stdout.flush()


def ctx_ids(event: dict[str, Any]) -> tuple[str, str, str]:
    sid, rid = event.get("supplier_id", ""), event.get("run_id", "")
    if not is_valid(sid, "sup") or not is_valid(rid, "run"):
        raise ValueError("invalid supplier or run id")
    return sid, rid, event.get("dataset_type", "")
