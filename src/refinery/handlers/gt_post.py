"""Ground Truth annotation-consolidation Lambda.

Keeps every worker answer (`answers`) so the CLI can store one human judgment per worker,
and a simple majority `label` (ties broken lexically; core.consolidate does the real merge).
"""

from __future__ import annotations

import json
import os
from collections import Counter
from typing import Any

import boto3

from refinery.aws.groundtruth import parse_s3_uri

ANSWER_FIELD = "category"  # name of the crowd-classifier in dataset_types._common.gt_template


def parse_answer(content: str | dict[str, Any]) -> str | None:
    """`{"category": {"label": "x"}}` -> `x`. Returns None for an unreadable answer."""
    try:
        obj = json.loads(content) if isinstance(content, str) else content
        value = obj[ANSWER_FIELD]
        return str(value["label"] if isinstance(value, dict) else value)
    except (ValueError, KeyError, TypeError):
        return None


def majority(labels: list[str]) -> str | None:
    if not labels:
        return None
    counts = Counter(labels)
    top = max(counts.values())
    return sorted(v for v, c in counts.items() if c == top)[0]


def consolidate_item(item: dict[str, Any], label_attribute: str) -> dict[str, Any]:
    answers = []
    for ann in item.get("annotations", []):
        label = parse_answer(ann.get("annotationData", {}).get("content", ""))
        if label is not None:
            answers.append({"workerId": ann["workerId"], "label": label})
    return {
        "datasetObjectId": item["datasetObjectId"],
        "consolidatedAnnotation": {
            "content": {
                label_attribute: {
                    "label": majority([a["label"] for a in answers]),
                    "answers": answers,
                }
            }
        },
    }


def handler(
    event: dict[str, Any], context: Any = None, s3_client: Any = None
) -> list[dict[str, Any]]:
    bucket, key = parse_s3_uri(event["payload"]["s3Uri"])
    s3 = s3_client or boto3.client("s3")
    items = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    attr = event.get("labelAttributeName") or os.environ.get(
        "REFINERY_LABEL_ATTRIBUTE", "issue-category"
    )
    return [consolidate_item(i, attr) for i in items]
