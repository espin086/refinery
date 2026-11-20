"""Supplier KMS keys and the per-supplier surrogate secret."""

from __future__ import annotations

import base64
import contextlib
from typing import cast

import boto3

from refinery.aws.clients import client
from refinery.config import Settings


def create_supplier_key(
    supplier_id: str, settings: Settings, session: boto3.Session | None = None
) -> str:
    kms = client("kms", settings, session)
    key = kms.create_key(
        Description=f"refinery {settings.stage} supplier {supplier_id}",
        Tags=[
            {"TagKey": "refinery:supplier_id", "TagValue": supplier_id},
            {"TagKey": "refinery:stage", "TagValue": settings.stage},
        ],
    )["KeyMetadata"]
    kms.create_alias(
        AliasName=f"alias/refinery-{settings.stage}-{supplier_id}", TargetKeyId=key["KeyId"]
    )
    with contextlib.suppress(Exception):  # rotation is best effort on emulators
        kms.enable_key_rotation(KeyId=key["KeyId"])
    return cast(str, key["Arn"])


def _region(arn: str) -> str | None:
    parts = arn.split(":")
    return parts[3] if len(parts) > 3 and parts[3] else None


def new_secret(key_arn: str, session: boto3.Session) -> tuple[bytes, str]:
    kms = session.client("kms", region_name=_region(key_arn) or session.region_name)
    r = kms.generate_data_key(KeyId=key_arn, NumberOfBytes=32)
    return r["Plaintext"], base64.b64encode(r["CiphertextBlob"]).decode()


def decrypt_secret(ciphertext_b64: str, session: boto3.Session) -> bytes:
    kms = session.client("kms")
    return cast(bytes, kms.decrypt(CiphertextBlob=base64.b64decode(ciphertext_b64))["Plaintext"])


def schedule_deletion(key_arn: str, days: int = 7, session: boto3.Session | None = None) -> None:
    s = session or boto3.Session()
    kms = s.client("kms", region_name=_region(key_arn) or s.region_name)
    kms.schedule_key_deletion(KeyId=key_arn.rsplit("/", 1)[-1], PendingWindowInDays=max(7, days))
