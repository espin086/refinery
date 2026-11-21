"""Stop training jobs that ran past their `refinery:deadline` tag (scheduled by EventBridge)."""

from __future__ import annotations

import logging
import os
from typing import Any

import boto3

from refinery.aws import sagemaker

log = logging.getLogger(__name__)


def handler(
    event: dict[str, Any] | None = None, context: Any = None, session: Any = None
) -> dict[str, Any]:
    stage = os.environ.get("REFINERY_STAGE", "poc")
    session = session or boto3.Session()
    stopped = []
    for job in sagemaker.overdue_jobs(session, f"refinery-{stage}-"):
        sagemaker.stop(session, job["name"])
        stopped.append(job["name"])
        log.warning("stopped overdue training job %s", job["name"])
    topic = os.environ.get("REFINERY_SNS_URGENT_ARN")
    if stopped and topic:
        session.client("sns").publish(
            TopicArn=topic,
            Subject="refinery: overdue training job stopped",
            Message="Stopped past their deadline: " + ", ".join(stopped),
        )
    return {"stopped": stopped}
