"""Ground Truth pre-annotation Lambda: shape one data object into the task input."""

from __future__ import annotations

from typing import Any


def handler(event: dict, context: Any = None) -> dict:
    obj = event["dataObject"]
    return {
        "taskInput": {"taskObject": obj["source"], "recordId": obj["record_id"]},
        "isHumanAnnotationRequired": "true",
    }
