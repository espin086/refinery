"""Analytics catalog rules (CONTRACTS section 22): partitions from object keys, snapshot rows.

Pure. Partition rule: a ledger partition is `(supplier_id, run_id, batch)` where `batch` is
`prelabel` for `<sid>/<rid>/prelabel/` and the job id for `<sid>/<rid>/judgments/<job_id>/`;
a dataset partition is `(dataset_type, version)` for `<type>/<version>/shards/`. Snapshot
rule: one flat row per control item, scalars as columns and maps as one JSON string, with
key material and tokens never copied.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any, NamedTuple

LEDGER_TABLE = "ledger"
RECORDS_TABLE = "dataset_records"
SNAPSHOT_TABLES = (
    "suppliers",
    "grants",
    "runs",
    "audit_events",
    "labeling_jobs",
    "approvals",
    "training_runs",
    "dataset_versions",
)
SNAPSHOT_PREFIX = "analytics/control"
RESULTS_PREFIX = "athena-results/"
USD_PER_TB = 5.0  # unverified for us-west-2; ADR 0020
_MIN_BILLED = 10 * 1024**2  # Athena bills at least 10 MB per query

_ULID = r"[0-9A-HJKMNP-TV-Z]{26}"
_PRELABEL = re.compile(rf"^(?P<sid>sup_{_ULID})/(?P<rid>run_{_ULID})/prelabel/[^/]+$")
_JUDGMENTS = re.compile(
    rf"^(?P<sid>sup_{_ULID})/(?P<rid>run_{_ULID})/judgments/(?P<job>[A-Za-z0-9._=-]+)/[^/]+$"
)
_SHARD = re.compile(r"^(?P<type>[a-z][a-z0-9-]{1,40})/(?P<version>\d{4}\.\d{2}\.\d+)/shards/[^/]+$")
_TYPE_TO_TABLE = {
    "supplier": "suppliers",
    "grant": "grants",
    "run": "runs",
    "audit": "audit_events",
    "job": "labeling_jobs",
    "approval": "approvals",
    "train": "training_runs",
}


class Partition(NamedTuple):
    values: tuple[str, ...]
    prefix: str  # key prefix inside the table's bucket, ending in "/"


def database_name(stage: str) -> str:
    """Glue database for a stage: `refinery_<stage>` with `-` as `_` (Glue allows no hyphen)."""
    return "refinery_" + stage.replace("-", "_")


def snapshot_key(table: str) -> str:
    if table not in SNAPSHOT_TABLES:
        raise ValueError(f"unknown snapshot table {table!r}")
    return f"{SNAPSHOT_PREFIX}/{table}/snapshot.jsonl.gz"


def ledger_partitions(keys: Iterable[str]) -> list[Partition]:
    """Ledger partitions among labeled-zone keys; `final/` and `gt/` objects never match."""
    found: set[Partition] = set()
    for key in keys:
        m = _PRELABEL.match(key)
        if m:
            sid, rid = m["sid"], m["rid"]
            found.add(Partition((sid, rid, "prelabel"), f"{sid}/{rid}/prelabel/"))
            continue
        m = _JUDGMENTS.match(key)
        if m:
            sid, rid, job = m["sid"], m["rid"], m["job"]
            found.add(Partition((sid, rid, job), f"{sid}/{rid}/judgments/{job}/"))
    return sorted(found)


def dataset_partitions(keys: Iterable[str]) -> list[Partition]:
    """`(dataset_type, version)` for every version that has at least one shard."""
    found: set[Partition] = set()
    for key in keys:
        m = _SHARD.match(key)
        if m:
            found.add(Partition((m["type"], m["version"]), f"{m['type']}/{m['version']}/shards/"))
    return sorted(found)


def _json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _int(v: Any) -> int | None:
    return int(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _sid(item: dict[str, Any]) -> str:
    return str(item.get("pk", "")).split("#", 1)[-1]


def _row(item: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    kind = item.get("type")
    table = _TYPE_TO_TABLE.get(str(kind))
    if table is None:
        return None  # tokens, pointers, buyers, licenses and shares are not copied
    g = item.get
    if kind == "supplier":
        return table, {"supplier_id": _sid(item), "name": g("name"), "created": g("created")}
    if kind == "grant":
        return table, {
            "grant_id": g("grant_id"),
            "supplier_id": _sid(item),
            "uses": list(g("uses") or []),
            "starts": g("starts"),
            "ends": g("ends"),
            "labeling_tiers": list(g("labeling_tiers") or []),
            "pooling": bool(g("pooling")),
            "outside_raw_review": bool(g("outside_raw_review")),
            "revoked": bool(g("revoked")),
        }
    if kind == "run":
        stats = g("stats") or {}
        return table, {
            "run_id": g("run_id"),
            "supplier_id": _sid(item),
            "dataset_type": g("dataset_type"),
            "status": g("status"),
            "created": g("created"),
            "source": g("source"),
            "records": _int(stats.get("records")),
            "chars": _int(stats.get("chars")),
            "shards": _int(stats.get("shards")),
            "stats_json": _json(stats),
        }
    if kind == "audit":
        return table, {
            "event_id": g("event_id"),
            "supplier_id": _sid(item),
            "at": g("at"),
            "action": g("action"),
            "actor": g("actor"),
            "detail_json": _json(g("detail") or {}),
        }
    if kind == "job":
        rest = {k: v for k, v in item.items() if k not in {"pk", "sk", "type"}}
        return table, {
            "job_id": g("job_id"),
            "supplier_id": _sid(item),
            "run_id": g("run_id"),
            "tier": g("tier"),
            "task": g("task"),
            "status": g("status"),
            "records": _int(g("records")),
            "consolidated": bool(g("consolidated")),
            "created": g("created"),
            "detail_json": _json(rest),
        }
    if kind == "approval":
        return table, {
            "run_id": str(g("sk", "")).split("#", 1)[-1],
            "supplier_id": _sid(item),
            "approved_by": g("approved_by"),
            "at": g("at"),
            "sha256": g("sha256"),
        }
    rest = {k: v for k, v in item.items() if k not in {"pk", "sk", "type"}}
    return table, {
        "trn_id": g("trn_id"),
        "dataset": g("dataset"),
        "instance": g("instance"),
        "spot": bool(g("spot")),
        "status": g("status"),
        "billable_seconds": _int(g("billable_seconds")),
        "training_seconds": _int(g("training_seconds")),
        "detail_json": _json(rest),
    }


def snapshot_rows(items: Iterable[dict[str, Any]], at: str) -> dict[str, list[dict[str, Any]]]:
    """Control items (plain Python values) to flat rows per snapshot table, stamped `at`."""
    out: dict[str, list[dict[str, Any]]] = {
        t: [] for t in SNAPSHOT_TABLES if t != "dataset_versions"
    }
    for item in items:
        hit = _row(item)
        if hit:
            out[hit[0]].append({**hit[1], "snapshot_at": at})
    return out


def version_row(
    manifest: dict[str, Any], scorecard: dict[str, Any] | None, at: str
) -> dict[str, Any]:
    """One `dataset_versions` row from a version's manifest and scorecard (CONTRACTS section 8)."""
    shards = manifest.get("shards") or []
    card = scorecard or {}
    recall = (card.get("recall") or {}).get("overall")
    dup = card.get("duplicate_rate")
    return {
        "dataset_type": manifest.get("dataset_type"),
        "version": manifest.get("version"),
        "created": manifest.get("created"),
        "label_tier": manifest.get("label_tier"),
        "records": _int(manifest.get("records")),
        "shards": len(shards),
        "bytes": sum(int(s.get("bytes", 0)) for s in shards),
        "suppliers": list(manifest.get("suppliers") or []),
        "pooled": bool(manifest.get("pooled")),
        "recall_overall": float(recall) if isinstance(recall, int | float) else None,
        "duplicate_rate": float(dup) if isinstance(dup, int | float) else None,
        "scorecard_json": _json(card),
        "snapshot_at": at,
    }


def to_jsonl(rows: Iterable[dict[str, Any]]) -> str:
    """One compact JSON object per line, the shape the Athena JSON reader needs."""
    return "".join(_json(r) + "\n" for r in rows)


def scan_cost_usd(scanned_bytes: int, usd_per_tb: float = USD_PER_TB) -> float:
    """Query price: bytes scanned, at least 10 MB, times the per-terabyte rate."""
    if scanned_bytes <= 0:
        return 0.0
    return max(scanned_bytes, _MIN_BILLED) / 1024**4 * usd_per_tb
