"""Publish, verify, share and export dataset versions (CONTRACTS sections 8 and 16)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from refinery.core import publish as pub
from refinery.core import recall as recall_core
from refinery.core import sharding
from refinery.core.ids import new_id
from refinery.core.keys import Zone, dataset_key
from refinery.core.models import Record
from refinery.dataset_types import registry
from refinery.ops import _data, _guard, buyers, intake
from refinery.ops._guard import Refused
from refinery.ops.context import Context

SHARD_BYTES = 32 * 2**20
EVAL_FRACTION = 0.1
SPLIT_SEED = 0
PUBLISHABLE = {"approved", "published"}
_REF = re.compile(r"^([a-z][a-z0-9-]{1,40})@(\d{4}\.\d{2}\.\d+)$")


def parse_ref(ref: str) -> tuple[str, str]:
    m = _REF.fullmatch(ref or "")
    if not m:
        raise Refused(f"{ref!r} is not TYPE@VERSION, for example support-tickets@2026.12.1")
    return m.group(1), m.group(2)


# -- publish -----------------------------------------------------------------------------------
def _final_records(st: Any, sid: str, rid: str) -> tuple[list[Record], str]:
    """Final records when labels were consolidated; otherwise clean records with model labels."""
    final = _data.read_records(st, Zone.LABELED, sid, rid, "final")
    if final:
        return final, "final"
    clean = _data.read_clean(st, sid, rid)
    return clean, "prelabeled"


def _with_model_labels(records: list[Record], judgments: Any, task: str) -> list[Record]:
    best = {}
    for j in sorted(
        (j for j in judgments if j.task == task and j.source == "model"), key=lambda j: j.at
    ):
        best[j.record_id] = j.value
    out = []
    for r in records:
        labels = dict(r.labels or {})
        if r.record_id in best:
            labels["final"] = {task: best[r.record_id]}
        out.append(r.model_copy(update={"labels": labels}))
    return out


def _combine_recall(runs: Any) -> dict[str, Any]:
    scores = []
    for r in runs:
        by = r.stats.get("recall_by_label") or {}
        if by:
            scores.append(
                {
                    "truth": sum(b.get("truth", 0) for b in by.values()),
                    "caught": sum(b.get("caught", 0) for b in by.values()),
                    "by_label": by,
                }
            )
    if scores:
        return recall_core.combine(scores)
    rec = [r.stats.get("recall") for r in runs if r.stats.get("recall") is not None]
    return {"recall": min(rec) if rec else None, "by_label": {}}


def publish(ctx: Context, dataset_type: str, version: str, run_ids: list[str]) -> dict[str, Any]:
    if not pub.is_valid_version(version):
        raise Refused(
            f"invalid version {version!r}; versions look like 2026.12.1 (YYYY.MM.N, N >= 1)"
        )
    plugin = registry.get(dataset_type)
    ctl = _data.control(ctx)
    st = _data.storage(ctx)
    if st.exists(Zone.DATASETS, dataset_key(dataset_type, version, "manifest.json")):
        raise Refused(
            f"{dataset_type}@{version} is already published; versions never change. "
            "Use the next one."
        )
    if not run_ids:
        raise Refused("name at least one run (--runs run_...)")
    runs = []
    for rid in dict.fromkeys(run_ids):
        run = _data.find_run(ctx, rid, ctl)
        if run.dataset_type != dataset_type:
            raise Refused(f"run {rid} is {run.dataset_type}, not {dataset_type}")
        if run.status not in PUBLISHABLE or ctl.get_approval(run.supplier_id, rid) is None:
            raise Refused(
                f"run {rid} ({run.status}) has no supplier approval: `refinery review approve`"
            )
        runs.append(run)
    today = datetime.now(UTC).date()
    grants = {}
    for sid in sorted({r.supplier_id for r in runs}):
        g = ctl.active_grant(sid, "training", today)
        if g is None:
            raise Refused(f"supplier {sid} has no active grant for `training`")
        grants[sid] = g
    ok, why = pub.check_pooling([r.supplier_id for r in runs], grants)
    if not ok:
        raise Refused(f"cannot pool these runs: {why}")
    if ctx.dry_run:
        return {
            "dry_run": True,
            "dataset_type": dataset_type,
            "version": version,
            "runs": [r.run_id for r in runs],
        }

    shards: list[dict[str, Any]] = []
    lineage_in: list[dict[str, Any]] = []
    source_mix: Counter[str] = Counter()
    seen: Counter[str] = Counter()
    total = human = labeled = excluded = 0
    n = 0
    for run in runs:
        sid, rid = run.supplier_id, run.run_id
        records, origin = _final_records(st, sid, rid)
        if origin == "prelabeled":
            records = _with_model_labels(records, _data.read_prelabels(st, sid, rid), plugin.task)
        rows = []
        for rec in records:
            lab = rec.labels or {}
            if lab.get("pii_flag"):
                excluded += 1
                continue
            rows.append(plugin.export(rec))
            source_mix[rec.source] += 1
            seen[hashlib.sha256("\n".join(plugin.get_texts(rec)).encode()).hexdigest()] += 1
            if (lab.get("final") or {}).get(plugin.task):
                labeled += 1
                human += (lab.get("human_votes") or 0) > 0
        total += len(rows)
        for chunk in sharding.shard(rows, SHARD_BYTES):
            name = f"part-{n:05d}.jsonl.gz"
            data = sharding.to_jsonl_gz(chunk)
            st.put_bytes(Zone.DATASETS, dataset_key(dataset_type, version, "shards", name), data)
            shards.append(
                {
                    "name": name,
                    "sha256": pub.sha256_hex(data),
                    "bytes": len(data),
                    "records": len(chunk),
                }
            )
            lineage_in.append(
                {"name": name, "suppliers": [sid], "grants": [grants[sid].grant_id], "runs": [rid]}
            )
            n += 1
    if total == 0:
        raise Refused("nothing to publish: every record was empty or flagged")
    agreements = [
        run.stats.get("labels", {}).get("agreement")
        for run in runs
        if run.stats.get("labels", {}).get("agreement") is not None
    ]
    agreement = min(agreements) if agreements else 1.0
    tier = pub.label_tier(labeled, human, agreement)
    created = datetime.now(UTC).isoformat(timespec="seconds")
    man = pub.manifest(
        dataset_type,
        version,
        created,
        tier,
        shards,
        [r.supplier_id for r in runs],
        len({r.supplier_id for r in runs}) > 1,
    )
    rec_sum = _combine_recall(runs)
    thr = ctx.settings.recall_threshold
    accuracies = [a for a in (run.stats.get("labels", {}).get("accuracy") for run in runs) if a]
    label_acc = None
    if accuracies:
        n_acc = sum(a["records"] for a in accuracies)
        label_acc = {
            "overall": sum(a["overall"] * a["records"] for a in accuracies) / n_acc,
            "records": n_acc,
        }
        label_acc["by_tier"] = {
            t: v.get("accuracy")
            for run in runs
            for t, v in (run.stats.get("labels", {}).get("tier_stats") or {}).items()
        }
    by_tier_agreement = {}
    for run in runs:
        for t, v in (run.stats.get("labels", {}).get("tier_stats") or {}).items():
            by_tier_agreement[t] = v.get("agreement_with_model")
    dup = sum(c - 1 for c in seen.values()) / total
    card_score = pub.scorecard(
        rec_sum, tier, by_tier_agreement, dict(source_mix), round(dup, 6), label_acc, thr
    )
    sources = [
        {"supplier": r.supplier_id, "run": r.run_id, "records": r.stats.get("records")}
        for r in runs
    ]
    audit = {
        "published_at": created,
        "published_by": _guard.actor(),
        "runs": [r.run_id for r in runs],
        "approvals": {r.run_id: ctl.get_approval(r.supplier_id, r.run_id) for r in runs},
        "grants": {sid: g.grant_id for sid, g in grants.items()},
        "pooling": why,
        "excluded_flagged_records": excluded,
    }

    def put(name: str, obj: object) -> None:
        body = json.dumps(obj, indent=2, sort_keys=True, default=str).encode()
        st.put_bytes(Zone.DATASETS, dataset_key(dataset_type, version, name), body)

    put("scorecard.json", card_score)
    put("lineage.json", pub.lineage(lineage_in))
    put("audit.json", audit)
    st.put_bytes(
        Zone.DATASETS,
        dataset_key(dataset_type, version, "dataset_card.md"),
        pub.dataset_card(man, card_score, sources).encode(),
    )
    put("manifest.json", man)  # last: a version exists once its manifest does
    for run in runs:
        if run.status == "approved":
            ctl.update_run(run.supplier_id, run.run_id, status="published")
        ctl.audit(
            run.supplier_id,
            "dataset-published",
            _guard.actor(),
            {"dataset_type": dataset_type, "version": version, "run_id": run.run_id},
        )
    return {
        "dataset_type": dataset_type,
        "version": version,
        "records": total,
        "shards": len(shards),
        "label_tier": tier,
        "suppliers": man["suppliers"],
        "pooled": man["pooled"],
        "excluded_flagged_records": excluded,
        "duplicate_rate": round(dup, 6),
    }


# -- verify ------------------------------------------------------------------------------------
def _manifest(st: Any, dataset_type: str, version: str) -> dict[str, Any]:
    key = dataset_key(dataset_type, version, "manifest.json")
    if not st.exists(Zone.DATASETS, key):
        raise Refused(f"{dataset_type}@{version} does not exist")
    return cast(dict[str, Any], st.get_json(Zone.DATASETS, key))


def _shard_key(dataset_type: str, version: str, name: str) -> str:
    parts = name.split("/") if "/" in name else ["shards", name]
    return dataset_key(dataset_type, version, *parts)


def verify(ctx: Context, dataset_type: str, version: str) -> dict[str, Any]:
    st = _data.storage(ctx)
    man = _manifest(st, dataset_type, version)
    problems, records = [], 0
    for s in man["shards"]:
        data = st.get_bytes(Zone.DATASETS, _shard_key(dataset_type, version, s["name"]))
        if hashlib.sha256(data).hexdigest() != s["sha256"]:
            problems.append(f"{s['name']}: sha256 differs from the manifest")
            continue
        if len(data) != s["bytes"]:
            problems.append(f"{s['name']}: {len(data)} bytes, manifest says {s['bytes']}")
        n = len(sharding.from_jsonl_gz(data))
        records += n
        if n != s["records"]:
            problems.append(f"{s['name']}: {n} records, manifest says {s['records']}")
    return {
        "dataset_type": dataset_type,
        "version": version,
        "ok": not problems,
        "shards_checked": len(man["shards"]),
        "records": records,
        "problems": problems,
    }


# -- share -------------------------------------------------------------------------------------
def share(
    ctx: Context, dataset_type: str, version: str, buyer_id: str, days: float = 7
) -> dict[str, Any]:
    ctl = _data.control(ctx)
    st = _data.storage(ctx)
    _manifest(st, dataset_type, version)
    buyers.get_buyer(ctx, buyer_id)
    lic = ctl.get_license(buyer_id, dataset_type)
    versions = (lic or {}).get("versions")
    if not lic or (versions != "*" and version not in (versions or [])):
        raise Refused(
            f"{buyer_id} has no license for {dataset_type}@{version}: "
            f"`refinery license add --buyer {buyer_id} --type {dataset_type} --use training`"
        )
    if days <= 0:
        raise Refused("--days must be positive")
    base = intake.broker_url(ctx)
    if ctx.dry_run:
        return {"dry_run": True, "buyer_id": buyer_id}
    now = int(time.time())
    expires = now + int(days * 86400)
    shr = new_id("shr", os.urandom(10), now * 1000)
    ctl.put_share(
        {
            "share_id": shr,
            "buyer": buyer_id,
            "dataset_type": dataset_type,
            "version": version,
            "expires": expires,
            "created": now,
        }
    )
    token = ctl.create_token("download", "none", shr, expires, 1000, 0)
    return {
        "url": f"{base}/d/{token}",
        "share_id": shr,
        "expires": datetime.fromtimestamp(expires, UTC).isoformat(),
    }


# -- export ------------------------------------------------------------------------------------
def _split_bucket(record_id: str) -> float:
    digest = hashlib.sha256(f"{SPLIT_SEED}:{record_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _fireworks_line(
    row: dict[str, Any], categories: Any
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    from refinery.training.data import INSTRUCTION

    meta = row.get("metadata") or {}
    label = str(meta.get("label") or "").strip()
    user = next((m["content"] for m in row["messages"] if m["role"] == "user"), "")
    if not label or not user:
        return None
    line = {
        "messages": [
            {"role": "system", "content": INSTRUCTION.format(categories=", ".join(categories))},
            {"role": "user", "content": user},
            {"role": "assistant", "content": label},
        ]
    }
    return line, {"record_id": meta.get("record_id"), "label": label}


def export(
    ctx: Context,
    dataset_type: str,
    version: str,
    *,
    profile: str = "fireworks",
    split: str = "train",
    dest: str,
) -> dict[str, Any]:
    """Write one split. Files: `<split>.jsonl` and, for fireworks, `<split>.ids.jsonl` beside it."""
    if profile not in {"fireworks", "default"}:
        raise Refused("--profile must be fireworks or default")
    if split not in {"train", "eval"}:
        raise Refused("--split must be train or eval")
    plugin = registry.get(dataset_type)
    st = _data.storage(ctx)
    man = _manifest(st, dataset_type, version)
    rows: list[dict[str, Any]] = []
    for s in man["shards"]:
        rows.extend(
            sharding.from_jsonl_gz(
                st.get_bytes(Zone.DATASETS, _shard_key(dataset_type, version, s["name"]))
            )
        )
    keep = []
    for r in rows:
        rid = str((r.get("metadata") or {}).get("record_id", ""))
        is_eval = _split_bucket(rid) < EVAL_FRACTION
        if (split == "eval") == is_eval:
            keep.append(r)
    lines: list[dict[str, Any]] = []
    ids: list[dict[str, Any]] = []
    if profile == "fireworks":
        for r in keep:
            made = _fireworks_line(r, plugin.categories)
            if made:
                lines.append(made[0])
                ids.append(made[1])
        if len(lines) < 3:
            raise Refused(
                f"the {split} split has {len(lines)} usable lines; Fireworks needs at least 3"
            )
    else:
        lines = keep
    body = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines).encode()
    ids_body = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in ids).encode()
    data_name, ids_name = f"{split}.jsonl", f"{split}.ids.jsonl"
    out: dict[str, Any] = {
        "dataset_type": dataset_type,
        "version": version,
        "profile": profile,
        "split": split,
        "lines": len(lines),
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    if dest.startswith("s3://"):
        bucket, _, prefix = dest[5:].partition("/")
        s = _guard.settings_or_refuse(ctx)
        base = prefix.strip("/")
        if bucket != s.bucket(Zone.ARTIFACTS) or not base:
            raise Refused(
                f"s3 destinations must be inside s3://{s.bucket(Zone.ARTIFACTS)}/<prefix>"
            )
        if not ctx.dry_run:
            st.put_bytes(Zone.ARTIFACTS, f"{base}/{data_name}", body)
            if ids:
                st.put_bytes(Zone.ARTIFACTS, f"{base}/{ids_name}", ids_body)
        out["data_uri"] = f"s3://{bucket}/{base}/{data_name}"
        if ids:
            out["ids_uri"] = f"s3://{bucket}/{base}/{ids_name}"
    else:
        d = Path(dest)
        if not ctx.dry_run:
            d.mkdir(parents=True, exist_ok=True)
            (d / data_name).write_bytes(body)
            if ids:
                (d / ids_name).write_bytes(ids_body)
        out["data_path"] = str(d / data_name)
        if ids:
            out["ids_path"] = str(d / ids_name)
    if ctx.dry_run:
        out["dry_run"] = True
    return out
