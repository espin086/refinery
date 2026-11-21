"""boto3 client construction. One place for retry and addressing settings."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.config import Config

from refinery.config import Settings


def session_or_default(settings: Settings, session: boto3.Session | None = None) -> boto3.Session:
    return session or boto3.Session(region_name=settings.region)


def _config(service: str) -> Config:
    kwargs: dict[str, Any] = {"retries": {"max_attempts": 6, "mode": "standard"}}
    if service == "s3":
        kwargs["signature_version"] = "s3v4"
        if os.environ.get("AWS_ENDPOINT_URL") or os.environ.get("AWS_ENDPOINT_URL_S3"):
            # Local S3 emulators have no bucket sub-domains.
            kwargs["s3"] = {"addressing_style": "path"}
    return Config(**kwargs)


def client(service: str, settings: Settings, session: boto3.Session | None = None) -> Any:
    """A boto3 client in the settings region, with standard retries and SigV4 for S3."""
    return session_or_default(settings, session).client(
        service, region_name=settings.region, config=_config(service)
    )


def resource(service: str, settings: Settings, session: boto3.Session | None = None) -> Any:
    return session_or_default(settings, session).resource(
        service, region_name=settings.region, config=_config(service)
    )
