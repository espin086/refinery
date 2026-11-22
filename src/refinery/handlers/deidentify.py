"""De-identify one quarantine shard into the clean zone."""

from __future__ import annotations

import functools
import os
import time
from collections.abc import Callable
from typing import Any

from refinery.aws.comprehend import ComprehendDetector, ComprehendEntityDetector
from refinery.aws.keys_kms import decrypt_secret
from refinery.aws.storage import Storage
from refinery.aws.tenant import session_for
from refinery.config import Settings
from refinery.core import recall, surrogates
from refinery.core.detectors import rules, secrets
from refinery.core.detectors.chain import merge, normalize_type
from refinery.core.keys import Zone, object_key, shard_name
from refinery.core.models import Entity, Record, Span
from refinery.dataset_types import registry
from refinery.handlers import _common as c


def _default_factory(settings: Settings) -> list[Any]:
    if settings.ner == "comprehend":
        return [ComprehendDetector()]
    if settings.ner == "comprehend+entities":
        return [ComprehendDetector(), ComprehendEntityDetector()]
    if settings.ner == "comprehend+gliner":
        return [ComprehendDetector(), _open_model()]
    if settings.ner == "comprehend+entities+gliner":
        return [ComprehendDetector(), _cross_checked()]
    return []


def _model_dir(ner: str) -> str:
    model_dir = os.environ.get("REFINERY_GLINER_MODEL_DIR")
    if not model_dir:
        raise RuntimeError(
            f"ner is {ner} but REFINERY_GLINER_MODEL_DIR is not set: "
            "deploy the deidentify function from the container image"
        )
    return model_dir


@functools.cache
def _open_model() -> Any:
    """The open model as the second scan. Built once per container."""
    from refinery.detectors.gliner import GlinerDetector

    threshold = float(os.environ.get("REFINERY_GLINER_THRESHOLD", "0.7"))
    return GlinerDetector(model_dir=_model_dir("comprehend+gliner"), threshold=threshold)


@functools.cache
def _cross_checked() -> Any:
    """Built once per container: loading the model takes seconds and about a gigabyte."""
    from refinery.detectors.gliner import CrossCheckedDetector, GlinerDetector

    model_dir = _model_dir("comprehend+entities+gliner")
    return CrossCheckedDetector(ComprehendEntityDetector(), GlinerDetector(model_dir=model_dir))


# Tests replace this to inject a stub NER detector.
detector_factory: Callable[[Settings], list[Any]] = _default_factory


def _local(text: str) -> list[Entity]:
    return rules.detect(text) + secrets.detect(text)


def deidentify_records(
    records: list[Record],
    dt: Any,
    secret: bytes,
    detectors: list[Any],
    truth: dict[str, list[Span]],
) -> tuple[list[Record], dict[str, Any], dict[str, Any] | None]:
    """Pure-ish core of the handler: returns clean records, stats and the recall score."""
    flat: list[str] = []
    spans_of: list[list[str]] = []
    for r in records:
        t = dt.get_texts(r)
        spans_of.append(t)
        flat.extend(t)
    ner: list[list[list[Entity]]] = [d.detect(flat) for d in detectors] if flat else []
    keep = dt.policy.replace_types | dt.policy.drop_types
    out: list[Record] = []
    by_type: dict[str, int] = {}
    total = 0
    scores: list[dict[str, Any]] = []
    pos = 0
    for r, texts in zip(records, spans_of, strict=True):
        new_texts: list[str] = []
        first_found: list[Entity] = []
        rec_counts: dict[str, int] = {}
        for j, text in enumerate(texts):
            ents = merge(_local(text), *[n[pos + j] for n in ner])
            ents = [e for e in ents if normalize_type(e.type) in keep]
            clean, counts = surrogates.apply(text, ents, secret, dt.policy.mode)
            new_texts.append(clean)
            for k, v in counts.items():
                rec_counts[k] = rec_counts.get(k, 0) + v
                by_type[k] = by_type.get(k, 0) + v
                total += v
            if j == 0:
                first_found = ents
        pos += len(texts)
        rec = dt.set_texts(r, new_texts).model_copy(
            update={
                "deid": {
                    "policy": dt.policy.name,
                    "detectors": ["rules", "secrets", *[d.name for d in detectors]],
                    "entities": sum(rec_counts.values()),
                    "by_type": rec_counts,
                    "mode": dt.policy.mode,
                }
            }
        )
        out.append(rec)
        if r.record_id in truth and texts:
            scores.append(recall.score(texts[0], truth[r.record_id], first_found))
    stats = {"entities_by_type": by_type, "entities": total}
    return out, stats, (recall.combine(scores) if scores else None)


def handler(event: Any, context: Any = None) -> dict[str, Any]:
    t0 = time.time()
    settings = c.settings()
    sid, rid, dtype = c.ctx_ids(event)
    shard = int(event["shard"])
    dt = registry.get(dtype)
    session = session_for(sid, rid, settings)
    storage = Storage(settings, session)
    control = c.tenant_control(sid, rid, settings)
    sup = control.get_supplier(sid)
    if sup is None:
        raise LookupError("unknown supplier")
    name = shard_name(shard)
    try:
        secret = decrypt_secret(sup["secret_ct"], session)
        rows = storage.get_jsonl_gz(
            Zone.QUARANTINE, object_key(Zone.QUARANTINE, sid, rid, "shards", name)
        )
        records = [Record(**r) for r in rows]
        truth: dict[str, list[Span]] = {}
        tkey = object_key(Zone.QUARANTINE, sid, rid, "truth", name)
        if storage.exists(Zone.QUARANTINE, tkey):
            for t in storage.get_jsonl_gz(Zone.QUARANTINE, tkey):
                truth[t["record_id"]] = [Span(**s) for s in t["spans"]]
        clean, stats, rec_score = deidentify_records(
            records, dt, secret, detector_factory(settings), truth
        )
        chars = sum(len(t) for r in records for t in dt.get_texts(r))
        secs = time.time() - t0
        out_stats = {
            "records": len(records),
            "chars": chars,
            "entities_by_type": stats["entities_by_type"],
            "seconds": round(secs, 3),
        }
        if rec_score is not None:
            out_stats["recall"] = rec_score
        kms = sup["kms_key_arn"]
        storage.put_jsonl_gz(
            Zone.CLEAN,
            object_key(Zone.CLEAN, sid, rid, "shards", name),
            [r.model_dump(mode="json") for r in clean],
            kms,
        )
        storage.put_json(
            Zone.CLEAN,
            object_key(Zone.CLEAN, sid, rid, "deid", f"{shard:05d}.json"),
            out_stats,
            kms,
        )
    except Exception as e:
        c.log("deidentify.error", supplier_id=sid, run_id=rid, shard=shard, error=type(e).__name__)
        c.emf("deidentify", dtype, errors=1)
        raise
    c.log(
        "deidentify.done",
        supplier_id=sid,
        run_id=rid,
        dataset_type=dtype,
        stage="deidentify",
        shard=shard,
        records=len(records),
        chars=chars,
        seconds=round(secs, 3),
    )
    c.emf("deidentify", dtype, records=len(records), chars=chars, seconds=secs)
    result: dict[str, Any] = {
        "shard": shard,
        "records": len(records),
        "chars": chars,
        "seconds": round(secs, 3),
    }
    if rec_score is not None:
        result["recall"] = {k: rec_score[k] for k in ("truth", "caught", "recall")}
    return result
