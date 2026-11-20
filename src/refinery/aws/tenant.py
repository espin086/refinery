"""Per-supplier credentials (tenant isolation layer 2, CONTRACTS section 6)."""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime, timedelta

import boto3

from refinery.config import Settings
from refinery.core.ids import is_valid

_REFRESH_MARGIN = timedelta(minutes=5)
_CACHE: dict[tuple[str, str], tuple[boto3.Session, datetime]] = {}
_LOCK = threading.Lock()


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


def session_for(supplier_id: str, run_id: str, settings: Settings) -> boto3.Session:
    """Session scoped to one supplier through `sts:AssumeRole` with a `supplier_id` session tag.

    With no data role configured the default session is returned ONLY outside Lambda (local
    tests, moto). Inside Lambda a missing data role is a deployment error and fails closed.
    """
    if not is_valid(supplier_id, "sup"):
        raise ValueError("invalid supplier id")
    if not settings.data_role_arn:
        if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
            raise RuntimeError("REFINERY_DATA_ROLE_ARN is not set: refusing to touch supplier data")
        return boto3.Session(region_name=settings.region)
    key = (settings.data_role_arn, supplier_id)
    now = datetime.now(UTC)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit[1] - _REFRESH_MARGIN > now:
            return hit[0]
    sts = boto3.client("sts", region_name=settings.region)
    resp = sts.assume_role(
        RoleArn=settings.data_role_arn,
        RoleSessionName=f"refinery-{supplier_id}"[:64],
        Tags=[{"Key": "supplier_id", "Value": supplier_id}],
        DurationSeconds=3600,
    )
    creds = resp["Credentials"]
    session = boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"],
        region_name=settings.region,
    )
    expiry = creds["Expiration"]
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    with _LOCK:
        _CACHE[key] = (session, expiry)
    return session
