"""S3 access by zone."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, cast

import boto3
from botocore.exceptions import ClientError

from refinery.aws.clients import client
from refinery.config import Settings
from refinery.core import sharding
from refinery.core.keys import Zone


class Storage:
    def __init__(self, settings: Settings, session: boto3.Session | None = None) -> None:
        self.settings = settings
        self.s3 = client("s3", settings, session)

    def _b(self, zone: Zone | str) -> str:
        return self.settings.bucket(zone)

    def put_bytes(
        self, zone: Zone | str, key: str, data: bytes, kms_key_id: str | None = None
    ) -> None:
        kw: dict[str, Any] = {"Bucket": self._b(zone), "Key": key, "Body": data}
        if kms_key_id:
            kw.update(ServerSideEncryption="aws:kms", SSEKMSKeyId=kms_key_id)
        self.s3.put_object(**kw)

    def get_bytes(self, zone: Zone | str, key: str) -> bytes:
        return cast(bytes, self.s3.get_object(Bucket=self._b(zone), Key=key)["Body"].read())

    def open_stream(self, zone: Zone | str, key: str) -> Any:
        return self.s3.get_object(Bucket=self._b(zone), Key=key)["Body"]

    def head(self, zone: Zone | str, key: str) -> dict[str, Any] | None:
        try:
            return cast(dict[str, Any], self.s3.head_object(Bucket=self._b(zone), Key=key))
        except ClientError as e:
            if e.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise

    def exists(self, zone: Zone | str, key: str) -> bool:
        return self.head(zone, key) is not None

    def put_json(
        self, zone: Zone | str, key: str, obj: object, kms_key_id: str | None = None
    ) -> None:
        import json

        self.put_bytes(zone, key, json.dumps(obj, separators=(",", ":")).encode(), kms_key_id)

    def get_json(self, zone: Zone | str, key: str) -> Any:
        import json

        return json.loads(self.get_bytes(zone, key))

    def put_jsonl_gz(
        self, zone: Zone | str, key: str, items: list[dict[str, Any]], kms_key_id: str | None = None
    ) -> None:
        self.put_bytes(zone, key, sharding.to_jsonl_gz(items), kms_key_id)

    def get_jsonl_gz(self, zone: Zone | str, key: str) -> list[dict[str, Any]]:
        return sharding.from_jsonl_gz(self.get_bytes(zone, key))

    def list_objects(self, zone: Zone | str, prefix: str) -> Iterator[dict[str, Any]]:
        pager = self.s3.get_paginator("list_objects_v2")
        for page in pager.paginate(Bucket=self._b(zone), Prefix=prefix):
            for o in page.get("Contents", []):
                yield {"key": o["Key"], "size": o["Size"]}

    def list_keys(self, zone: Zone | str, prefix: str) -> list[str]:
        return [o["key"] for o in self.list_objects(zone, prefix)]

    def delete_prefix(self, zone: Zone | str, prefix: str) -> int:
        keys = self.list_keys(zone, prefix)
        for i in range(0, len(keys), 1000):
            self.s3.delete_objects(
                Bucket=self._b(zone),
                Delete={"Objects": [{"Key": k} for k in keys[i : i + 1000]], "Quiet": True},
            )
        return len(keys)

    # -- multipart ---------------------------------------------------------------------------
    def create_multipart(self, zone: Zone | str, key: str, kms_key_id: str | None = None) -> str:
        kw: dict[str, Any] = {"Bucket": self._b(zone), "Key": key}
        if kms_key_id:
            kw.update(ServerSideEncryption="aws:kms", SSEKMSKeyId=kms_key_id)
        return cast(str, self.s3.create_multipart_upload(**kw)["UploadId"])

    def presign_part(
        self, zone: Zone | str, key: str, upload_id: str, part_number: int, expires: int = 900
    ) -> str:
        return cast(
            str,
            self.s3.generate_presigned_url(
                "upload_part",
                Params={
                    "Bucket": self._b(zone),
                    "Key": key,
                    "UploadId": upload_id,
                    "PartNumber": part_number,
                },
                ExpiresIn=expires,
            ),
        )

    def list_parts(self, zone: Zone | str, key: str, upload_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        marker = 0
        while True:
            r = self.s3.list_parts(
                Bucket=self._b(zone), Key=key, UploadId=upload_id, PartNumberMarker=marker
            )
            out.extend(r.get("Parts", []))
            if not r.get("IsTruncated"):
                return out
            marker = r["NextPartNumberMarker"]

    def complete_multipart(
        self, zone: Zone | str, key: str, upload_id: str, parts: list[dict[str, Any]]
    ) -> None:
        self.s3.complete_multipart_upload(
            Bucket=self._b(zone),
            Key=key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {"PartNumber": int(p["PartNumber"]), "ETag": p["ETag"]}
                    for p in sorted(parts, key=lambda p: int(p["PartNumber"]))
                ]
            },
        )

    def presign_get(
        self, zone: Zone | str, key: str, expires: int = 900, filename: str | None = None
    ) -> str:
        params = {"Bucket": self._b(zone), "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return cast(
            str, self.s3.generate_presigned_url("get_object", Params=params, ExpiresIn=expires)
        )
