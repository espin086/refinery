"""Control table access (CONTRACTS section 4). Floats are stored as Decimal and read back."""

from __future__ import annotations

import base64
import hashlib
import os
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from refinery.aws.clients import resource
from refinery.config import Settings
from refinery.core import grants as grants_core
from refinery.core import runstate
from refinery.core.ids import new_id
from refinery.core.models import Grant, Run

DEFAULT_SOURCING = {
    "redaction_site": "internal",
    "held_review": "internal",
    "workforce": "auto",
    "rule": "internal-first",
}


def _to_ddb(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_to_ddb(v) for v in obj]
    return obj


def _from_ddb(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    if isinstance(obj, dict):
        return {k: _from_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_ddb(v) for v in obj]
    return obj


def _strip(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in _from_ddb(item).items() if k not in {"pk", "sk"}}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _epoch(value: Any) -> float | None:
    """Accept epoch seconds, an ISO date or an ISO datetime; None means no expiry."""
    if value in (None, "", "*"):
        return None
    if isinstance(value, int | float | Decimal):
        return float(value)
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=UTC)).timestamp()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, 23, 59, 59, tzinfo=UTC).timestamp()
    s = str(value)
    try:
        return float(s)
    except ValueError:
        pass
    d = datetime.fromisoformat(s)
    if len(s) == 10:
        d = d.replace(hour=23, minute=59, second=59)
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).timestamp()


def is_expired(value: Any, now: float | None = None) -> bool:
    e = _epoch(value)
    return e is not None and (time.time() if now is None else now) >= e


class Control:
    def __init__(self, settings: Settings, session: boto3.Session | None = None) -> None:
        self.settings = settings
        self.table = resource("dynamodb", settings, session).Table(settings.table)

    # -- generic -----------------------------------------------------------------------------
    def _query(self, pk: str, prefix: str | None = None) -> list[dict[str, Any]]:
        cond = Key("pk").eq(pk)
        if prefix:
            cond = cond & Key("sk").begins_with(prefix)
        out: list[dict[str, Any]] = []
        kw: dict[str, Any] = {"KeyConditionExpression": cond}
        while True:
            r = self.table.query(**kw)
            out.extend(r["Items"])
            if "LastEvaluatedKey" not in r:
                return out
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]

    def _scan(self, flt: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        kw: dict[str, Any] = {"FilterExpression": flt}
        while True:
            r = self.table.scan(**kw)
            out.extend(r["Items"])
            if "LastEvaluatedKey" not in r:
                return out
            kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]

    def _get(self, pk: str, sk: str) -> dict[str, Any] | None:
        return cast(
            dict[str, Any] | None,
            self.table.get_item(Key={"pk": pk, "sk": sk}, ConsistentRead=True).get("Item"),
        )

    # -- suppliers ---------------------------------------------------------------------------
    def put_supplier(
        self, sid: str, name: str, profile: dict[str, Any], kms_key_arn: str, secret_ct: str
    ) -> None:
        self.table.put_item(
            Item=_to_ddb(
                {
                    "pk": f"SUP#{sid}",
                    "sk": "PROFILE",
                    "type": "supplier",
                    "name": name,
                    "profile": profile or {},
                    "kms_key_arn": kms_key_arn,
                    "secret_ct": secret_ct,
                    "sourcing": dict(DEFAULT_SOURCING),
                    "created": _now_iso(),
                }
            )
        )

    def get_supplier(self, sid: str) -> dict[str, Any] | None:
        item = self._get(f"SUP#{sid}", "PROFILE")
        if not item:
            return None
        d = _strip(item)
        d["supplier_id"] = sid
        return d

    def list_suppliers(self) -> list[dict[str, Any]]:
        items = self._scan(Attr("sk").eq("PROFILE") & Attr("type").eq("supplier"))
        out = []
        for i in items:
            d = _strip(i)
            d["supplier_id"] = i["pk"].split("#", 1)[1]
            out.append(d)
        return sorted(out, key=lambda d: d.get("created", ""))

    def set_sourcing(self, sid: str, sourcing: dict[str, Any]) -> dict[str, Any]:
        sup = self.get_supplier(sid)
        if sup is None:
            raise KeyError(sid)
        merged = {**DEFAULT_SOURCING, **sup.get("sourcing", {}), **sourcing}
        self.table.update_item(
            Key={"pk": f"SUP#{sid}", "sk": "PROFILE"},
            UpdateExpression="SET sourcing = :s",
            ExpressionAttributeValues={":s": merged},
        )
        return merged

    # -- grants ------------------------------------------------------------------------------
    def put_grant(self, grant: Grant) -> None:
        item = {
            "pk": f"SUP#{grant.supplier_id}",
            "sk": f"GRANT#{grant.grant_id}",
            "type": "grant",
            **grant.model_dump(mode="json"),
        }
        self.table.put_item(Item=_to_ddb(item))

    def list_grants(self, sid: str) -> list[Grant]:
        fields = set(Grant.model_fields)
        return [
            Grant(**{k: v for k, v in _strip(i).items() if k in fields})
            for i in self._query(f"SUP#{sid}", "GRANT#")
        ]

    def active_grant(self, sid: str, use: str, today: date) -> Grant | None:
        ok = [g for g in self.list_grants(sid) if grants_core.allows(g, use, today)[0]]
        return max(ok, key=lambda g: (g.starts, g.grant_id)) if ok else None

    def revoke_grant(self, sid: str, gid: str) -> None:
        self.table.update_item(
            Key={"pk": f"SUP#{sid}", "sk": f"GRANT#{gid}"},
            UpdateExpression="SET revoked = :t",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeValues={":t": True},
        )

    # -- runs --------------------------------------------------------------------------------
    @staticmethod
    def _run_from(item: dict[str, Any]) -> Run:
        d = _strip(item)
        return Run(**{k: v for k, v in d.items() if k in Run.model_fields})

    def put_run(self, run: Run) -> None:
        item = {
            "pk": f"SUP#{run.supplier_id}",
            "sk": f"RUN#{run.run_id}",
            "type": "run",
            **run.model_dump(mode="json"),
        }
        self.table.put_item(Item=_to_ddb(item))
        self.table.put_item(
            Item={
                "pk": f"RUN#{run.run_id}",
                "sk": "RUN",
                "type": "run-pointer",
                "supplier_id": run.supplier_id,
            }
        )

    def get_run(self, sid: str, rid: str) -> Run | None:
        item = self._get(f"SUP#{sid}", f"RUN#{rid}")
        return self._run_from(item) if item else None

    def find_run(self, rid: str) -> Run | None:
        ptr = self._get(f"RUN#{rid}", "RUN")
        return self.get_run(ptr["supplier_id"], rid) if ptr else None

    def update_run(
        self, sid: str, rid: str, status: str | None = None, stats: dict[str, Any] | None = None
    ) -> Run:
        for _ in range(4):
            run = self.get_run(sid, rid)
            if run is None:
                raise KeyError(rid)
            if (
                status is not None
                and status != run.status
                and not runstate.can_move(run.status, status)
            ):
                raise ValueError(f"run {rid} cannot move {run.status} -> {status}")
            new_status = status or run.status
            merged = {**run.stats, **(stats or {})}
            try:
                self.table.update_item(
                    Key={"pk": f"SUP#{sid}", "sk": f"RUN#{rid}"},
                    UpdateExpression="SET #s = :n, stats = :st",
                    ConditionExpression="#s = :cur",
                    ExpressionAttributeNames={"#s": "status"},
                    ExpressionAttributeValues=_to_ddb(
                        {":n": new_status, ":st": merged, ":cur": run.status}
                    ),
                )
                return run.model_copy(update={"status": new_status, "stats": merged})
            except ClientError as e:
                if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
        raise RuntimeError(f"run {rid} changed concurrently")

    def list_runs(self, sid: str | None = None) -> list[Run]:
        if sid:
            items = self._query(f"SUP#{sid}", "RUN#")
        else:
            items = self._scan(Attr("type").eq("run") & Attr("pk").begins_with("SUP#"))
        return sorted((self._run_from(i) for i in items), key=lambda r: r.created)

    # -- audit -------------------------------------------------------------------------------
    def audit(self, sid: str, action: str, actor: str, detail: dict[str, Any] | None = None) -> str:
        evt = new_id("evt", os.urandom(10), int(time.time() * 1000))
        ts = _now_iso()
        self.table.put_item(
            Item=_to_ddb(
                {
                    "pk": f"SUP#{sid}",
                    "sk": f"AUDIT#{ts}#{evt}",
                    "type": "audit",
                    "action": action,
                    "actor": actor,
                    "detail": detail or {},
                    "event_id": evt,
                    "at": ts,
                }
            ),
            ConditionExpression="attribute_not_exists(pk)",
        )
        return evt

    def list_audit(self, sid: str) -> list[dict[str, Any]]:
        return [_strip(i) for i in self._query(f"SUP#{sid}", "AUDIT#")]

    # -- tokens ------------------------------------------------------------------------------
    def create_token(
        self,
        direction: str,
        supplier_id: str,
        ref_id: str,
        expires_epoch: int,
        uses: int,
        max_bytes: int,
    ) -> str:
        if direction not in {"upload", "download"}:
            raise ValueError("direction must be upload or download")
        raw = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
        item = {
            "pk": f"TOKEN#{_hash_token(raw)}",
            "sk": "TOKEN",
            "type": "token",
            "direction": direction,
            "supplier_id": supplier_id,
            "ref_id": ref_id,
            "expires": int(expires_epoch),
            "uses_left": int(uses),
            "revoked": False,
            "max_bytes": int(max_bytes),
            "uploads": {},
            "ttl": int(expires_epoch) + 86400,
        }
        item["share_id" if direction == "download" else "run_id"] = ref_id
        self.table.put_item(Item=item)
        return raw

    def _token_item(self, raw: str) -> dict[str, Any] | None:
        return self._get(f"TOKEN#{_hash_token(raw)}", "TOKEN")

    def get_token(self, raw: str) -> dict[str, Any] | None:
        if not raw or len(raw) > 128:
            return None
        item = self._token_item(raw)
        if not item:
            return None
        d = _strip(item)
        if d.get("revoked") or d.get("uses_left", 0) <= 0 or is_expired(d.get("expires")):
            return None
        return d

    def update_token(self, raw: str, **fields: Any) -> None:
        if not fields:
            return
        names = {f"#f{i}": k for i, k in enumerate(fields)}
        values = {f":v{i}": v for i, v in enumerate(fields.values())}
        expr = "SET " + ", ".join(f"#f{i} = :v{i}" for i in range(len(fields)))
        self.table.update_item(
            Key={"pk": f"TOKEN#{_hash_token(raw)}", "sk": "TOKEN"},
            UpdateExpression=expr,
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=_to_ddb(values),
        )

    def register_upload(self, raw: str, upload_id: str, key: str) -> None:
        self.table.update_item(
            Key={"pk": f"TOKEN#{_hash_token(raw)}", "sk": "TOKEN"},
            UpdateExpression="SET uploads.#u = :k, upload_id = :u, object_key = :k",
            ConditionExpression="attribute_exists(pk)",
            ExpressionAttributeNames={"#u": upload_id},
            ExpressionAttributeValues={":k": key, ":u": upload_id},
        )

    def consume_token(self, raw: str) -> bool:
        try:
            self.table.update_item(
                Key={"pk": f"TOKEN#{_hash_token(raw)}", "sk": "TOKEN"},
                UpdateExpression="SET uses_left = uses_left - :one",
                ConditionExpression="attribute_exists(pk) AND uses_left > :zero",
                ExpressionAttributeValues={":one": 1, ":zero": 0},
            )
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def revoke_tokens_for(self, ref_id: str) -> int:
        items = self._scan(Attr("type").eq("token") & Attr("ref_id").eq(ref_id))
        for i in items:
            self.table.update_item(
                Key={"pk": i["pk"], "sk": i["sk"]},
                UpdateExpression="SET revoked = :t",
                ExpressionAttributeValues={":t": True},
            )
        return len(items)

    # -- jobs, approvals ---------------------------------------------------------------------
    def put_job(self, sid: str, job: dict[str, Any]) -> None:
        self.table.put_item(
            Item=_to_ddb({**job, "pk": f"SUP#{sid}", "sk": f"JOB#{job['job_id']}", "type": "job"})
        )

    def get_job(self, sid: str, job_id: str) -> dict[str, Any] | None:
        item = self._get(f"SUP#{sid}", f"JOB#{job_id}")
        return _strip(item) if item else None

    def list_jobs(self, sid: str, run_id: str | None = None) -> list[dict[str, Any]]:
        jobs = [_strip(i) for i in self._query(f"SUP#{sid}", "JOB#")]
        return [j for j in jobs if run_id is None or j.get("run_id") == run_id]

    def put_approval(self, sid: str, rid: str, by: str, sha256: str) -> None:
        self.table.put_item(
            Item={
                "pk": f"SUP#{sid}",
                "sk": f"APPROVAL#{rid}",
                "type": "approval",
                "approved_by": by,
                "sha256": sha256,
                "at": _now_iso(),
            }
        )

    def get_approval(self, sid: str, rid: str) -> dict[str, Any] | None:
        item = self._get(f"SUP#{sid}", f"APPROVAL#{rid}")
        return _strip(item) if item else None

    # -- buyers, licenses, shares ------------------------------------------------------------
    def put_buyer(self, buyer_id: str, name: str) -> None:
        self.table.put_item(
            Item={
                "pk": f"BUYER#{buyer_id}",
                "sk": "PROFILE",
                "type": "buyer",
                "name": name,
                "created": _now_iso(),
            }
        )

    def put_license(
        self,
        buyer_id: str,
        dataset_type: str,
        versions: Any,
        uses: list[str],
        expires: Any = None,
    ) -> None:
        item = {
            "pk": f"BUYER#{buyer_id}",
            "sk": f"LICENSE#{dataset_type}",
            "type": "license",
            "versions": versions,
            "uses": list(uses),
        }
        if expires is not None:
            item["expires"] = expires
        self.table.put_item(Item=_to_ddb(item))

    def get_license(self, buyer_id: str, dataset_type: str) -> dict[str, Any] | None:
        item = self._get(f"BUYER#{buyer_id}", f"LICENSE#{dataset_type}")
        return _strip(item) if item else None

    def put_share(self, share: dict[str, Any]) -> None:
        shr = share.get("share_id") or share["shr"]
        self.table.put_item(
            Item=_to_ddb(
                {**share, "share_id": shr, "pk": f"SHARE#{shr}", "sk": "SHARE", "type": "share"}
            )
        )

    def get_share(self, shr: str) -> dict[str, Any] | None:
        item = self._get(f"SHARE#{shr}", "SHARE")
        return _strip(item) if item else None
