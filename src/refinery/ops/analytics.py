"""Athena analytics (CONTRACTS section 22): catalog sync, saved queries, running a query.

`sync` makes existing data queryable: it registers ledger and dataset partitions in the Glue
catalog and rewrites the control-table snapshot in the artifacts zone. Nothing here reads the
quarantine or clean zones, and no record text is logged.
"""

from __future__ import annotations

import gzip
import json
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import ClientError

from refinery.aws.control import _from_ddb
from refinery.core import analytics as core
from refinery.core.keys import Zone, dataset_key
from refinery.ops._guard import Refused
from refinery.ops.context import Context

_DONE = {"SUCCEEDED", "FAILED", "CANCELLED"}
MAX_ROWS = 1000


def _names(ctx: Context) -> tuple[str, str]:
    extra = ctx.settings.extra
    db, wg = extra.get("analytics_database"), extra.get("analytics_workgroup")
    if not db or not wg:
        raise Refused("analytics is not deployed: run `refinery infra up analytics`")
    return str(db), str(wg)


def _usd_per_tb() -> float:
    """The Athena rate from the price table, so the estimate follows an edited price."""
    from refinery.ops.report import load_prices

    entry = load_prices().get("athena_tb_scanned") or {}
    return float(entry.get("value", core.USD_PER_TB))


def _client(ctx: Context, name: str) -> Any:
    return ctx.session.client(name, region_name=ctx.settings.region)


def _keys(s3: Any, bucket: str) -> Iterable[str]:
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        for o in page.get("Contents", []):
            yield o["Key"]


def _register(glue: Any, db: str, table: str, bucket: str, parts: list[core.Partition]) -> int:
    """Add the partitions the catalog does not have yet. Returns how many were added."""
    have = {
        tuple(p["Values"])
        for page in glue.get_paginator("get_partitions").paginate(DatabaseName=db, TableName=table)
        for p in page.get("Partitions", [])
    }
    new = [p for p in parts if p.values not in have]
    if not new:
        return 0
    sd = glue.get_table(DatabaseName=db, Name=table)["Table"]["StorageDescriptor"]
    for i in range(0, len(new), 100):
        glue.batch_create_partition(
            DatabaseName=db,
            TableName=table,
            PartitionInputList=[
                {
                    "Values": list(p.values),
                    "StorageDescriptor": {**sd, "Location": f"s3://{bucket}/{p.prefix}"},
                }
                for p in new[i : i + 100]
            ],
        )
    return len(new)


def _scan(ctx: Context) -> list[dict[str, Any]]:
    table = ctx.session.resource("dynamodb", region_name=ctx.settings.region).Table(
        ctx.settings.table
    )
    items: list[dict[str, Any]] = []
    kw: dict[str, Any] = {}
    while True:
        r = table.scan(**kw)
        items.extend(_from_ddb(i) for i in r["Items"])
        if "LastEvaluatedKey" not in r:
            return items
        kw["ExclusiveStartKey"] = r["LastEvaluatedKey"]


def _get_json(s3: Any, bucket: str, key: str) -> dict[str, Any] | None:
    try:
        return dict(json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read()))
    except ClientError as e:
        if e.response["Error"]["Code"] in {"NoSuchKey", "404"}:
            return None
        raise


def sync(ctx: Context, *, glue: Any = None, s3: Any = None) -> dict[str, Any]:
    """Register new partitions and rewrite the control snapshot. Safe to run again."""
    db, _ = _names(ctx)
    s = ctx.settings
    glue = glue or _client(ctx, "glue")
    s3 = s3 or _client(ctx, "s3")
    labeled, datasets, artifacts = (
        s.bucket(Zone.LABELED),
        s.bucket(Zone.DATASETS),
        s.bucket(Zone.ARTIFACTS),
    )
    ledger_parts = core.ledger_partitions(_keys(s3, labeled))
    dataset_parts = core.dataset_partitions(_keys(s3, datasets))
    added_ledger = _register(glue, db, core.LEDGER_TABLE, labeled, ledger_parts)
    added_datasets = _register(glue, db, core.RECORDS_TABLE, datasets, dataset_parts)

    at = datetime.now(UTC).isoformat()
    tables = core.snapshot_rows(_scan(ctx), at)
    versions = []
    for p in dataset_parts:
        dtype, version = p.values
        manifest = _get_json(s3, datasets, dataset_key(dtype, version, "manifest.json"))
        if manifest:  # a version exists once its manifest does (CONTRACTS section 8)
            card = _get_json(s3, datasets, dataset_key(dtype, version, "scorecard.json"))
            versions.append(core.version_row(manifest, card, at))
    tables["dataset_versions"] = versions
    for name, rows in tables.items():
        s3.put_object(
            Bucket=artifacts,
            Key=core.snapshot_key(name),
            Body=gzip.compress(core.to_jsonl(rows).encode("utf-8")),
        )
    return {
        "database": db,
        "ledger_partitions": len(ledger_parts),
        "ledger_partitions_added": added_ledger,
        "dataset_partitions": len(dataset_parts),
        "dataset_partitions_added": added_datasets,
        "snapshot_at": at,
        "snapshot_rows": {name: len(rows) for name, rows in sorted(tables.items())},
    }


def queries(ctx: Context, *, athena: Any = None) -> dict[str, Any]:
    """The saved queries of the stage's workgroup (the dashboard panels)."""
    _, wg = _names(ctx)
    athena = athena or _client(ctx, "athena")
    ids: list[str] = []
    kw: dict[str, Any] = {"WorkGroup": wg}
    while True:
        r = athena.list_named_queries(**kw)
        ids.extend(r.get("NamedQueryIds", []))
        if not r.get("NextToken"):
            break
        kw["NextToken"] = r["NextToken"]
    found: list[dict[str, Any]] = []
    for i in range(0, len(ids), 50):
        got = athena.batch_get_named_query(NamedQueryIds=ids[i : i + 50])
        found.extend(got.get("NamedQueries", []))
    rows = [
        {"name": q["Name"], "description": q.get("Description", ""), "sql": q["QueryString"]}
        for q in sorted(found, key=lambda q: q["Name"])
    ]
    return {"workgroup": wg, "queries": rows}


def query(
    ctx: Context,
    *,
    sql: str | None = None,
    name: str | None = None,
    timeout_s: int = 300,
    athena: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run one statement, or a saved query by name, and return up to 1,000 rows."""
    db, wg = _names(ctx)
    if bool(sql) == bool(name):
        raise Refused("give exactly one of --sql or --name")
    athena = athena or _client(ctx, "athena")
    if name:
        saved = {q["name"]: q["sql"] for q in queries(ctx, athena=athena)["queries"]}
        if name not in saved:
            raise Refused(f"no saved query {name!r}; choose one of: {', '.join(saved) or 'none'}")
        sql = saved[name]
    qid = athena.start_query_execution(
        QueryString=sql, WorkGroup=wg, QueryExecutionContext={"Database": db}
    )["QueryExecutionId"]
    waited = 0.0
    while True:
        ex = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = ex["Status"]["State"]
        if state in _DONE:
            break
        if waited >= timeout_s:
            raise TimeoutError(f"query {qid} is still {state} after {timeout_s}s")
        sleep(1.0)
        waited += 1.0
    scanned = int(ex.get("Statistics", {}).get("DataScannedInBytes", 0))
    out: dict[str, Any] = {
        "query_id": qid,
        "state": state,
        "scanned_bytes": scanned,
        "estimated_cost_usd": round(core.scan_cost_usd(scanned, _usd_per_tb()), 6),
    }
    if state != "SUCCEEDED":
        out["ok"] = False
        out["reason"] = ex["Status"].get("StateChangeReason", "")
        return out
    res = athena.get_query_results(QueryExecutionId=qid, MaxResults=MAX_ROWS)
    cols = [c["Name"] for c in res["ResultSet"]["ResultSetMetadata"]["ColumnInfo"]]
    data = [[c.get("VarCharValue") for c in r["Data"]] for r in res["ResultSet"]["Rows"]]
    if data and data[0] == cols:  # SELECT results repeat the header as the first row
        data = data[1:]
    out["rows"] = [dict(zip(cols, r, strict=False)) for r in data]
    out["truncated"] = bool(res.get("NextToken"))
    return out
