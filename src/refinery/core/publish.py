"""Manifest, scorecard, lineage and dataset card for a published dataset version."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from refinery.core.models import Grant

_VERSION = re.compile(r"\d{4}\.(?:0[1-9]|1[0-2])\.[1-9]\d*")


def is_valid_version(v: str) -> bool:
    return bool(_VERSION.fullmatch(v or ""))


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest(
    dataset_type: str,
    version: str,
    created_iso: str,
    label_tier: str,
    shards: list[dict[str, Any]],
    suppliers: list[str],
    pooled: bool,
) -> dict[str, Any]:
    return {
        "dataset_type": dataset_type,
        "version": version,
        "created": created_iso,
        "label_tier": label_tier,
        "records": sum(s.get("records", 0) for s in shards),
        "shards": [
            {k: s[k] for k in ("name", "sha256", "bytes", "records") if k in s} for s in shards
        ],
        "suppliers": sorted(set(suppliers)),
        "pooled": pooled,
    }


def scorecard(
    recall: dict[str, Any],
    label_tier: str,
    agreement: dict[str, Any],
    source_mix: dict[str, Any],
    duplicate_rate: float,
    label_accuracy: dict[str, Any] | None = None,
    threshold: float = 0.99,
) -> dict[str, Any]:
    out = {
        "recall": {
            "overall": recall.get("recall"),
            "by_type": {k: v.get("recall") for k, v in recall.get("by_label", {}).items()},
            "threshold": threshold,
        },
        "label_tier": label_tier,
        "agreement": {"by_tier": agreement},
        "source_mix": source_mix,
        "duplicate_rate": duplicate_rate,
    }
    if label_accuracy is not None:
        out["label_accuracy"] = label_accuracy
    return out


def lineage(shards: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "shards": [
            {
                "name": s["name"],
                "suppliers": sorted(set(s.get("suppliers", []))),
                "grants": sorted(set(s.get("grants", []))),
                "runs": sorted(set(s.get("runs", []))),
            }
            for s in shards
        ]
    }


def dataset_card(
    manifest: dict[str, Any], scorecard: dict[str, Any], sources: list[dict[str, Any]]
) -> str:
    rec = scorecard.get("recall", {})
    overall = rec.get("overall")
    lines = [
        f"# {manifest['dataset_type']} {manifest['version']}",
        "",
        f"Created {manifest['created']}. {manifest['records']} records in "
        f"{len(manifest['shards'])} shards. Label tier: **{manifest['label_tier']}**.",
        "",
        "## De-identification",
        "",
        f"- Recall on the checked sample: {overall if overall is None else f'{overall:.4f}'} "
        f"(release threshold {rec.get('threshold')}).",
        f"- Duplicate rate: {scorecard.get('duplicate_rate')}.",
        f"- Pooled across suppliers: {'yes' if manifest.get('pooled') else 'no'}.",
        "",
        "## Label quality",
        "",
        f"- Agreement by tier: {scorecard.get('agreement', {}).get('by_tier')}.",
    ]
    if "label_accuracy" in scorecard:
        lines.append(f"- Accuracy against known labels: {scorecard['label_accuracy']}.")
    lines += ["", "## Sources", ""]
    for s in sources:
        lines.append("- " + ", ".join(f"{k}: {v}" for k, v in s.items()))
    if not sources:
        lines.append("- None recorded.")
    lines += ["", "## Source mix", "", f"{scorecard.get('source_mix')}", ""]
    return "\n".join(lines)


def check_pooling(supplier_ids: list[str], grants: dict[str, Grant]) -> tuple[bool, str]:
    """Pooling several suppliers needs every one of them to have a grant that allows it."""
    ids = sorted(set(supplier_ids))
    if len(ids) <= 1:
        return True, "single-supplier"
    for sid in ids:
        g = grants.get(sid)
        if g is None:
            return False, f"no-grant:{sid}"
        if g.revoked:
            return False, f"revoked:{sid}"
        if not g.pooling:
            return False, f"pooling-not-granted:{sid}"
    return True, "ok"


def label_tier(
    records_total: int, human_labeled: int, agreement: float, min_agreement: float = 0.8
) -> str:
    """Tier of a version. `records_total` counts records that carry any label.

    No labels: `clean`. Every labeled record human-checked at agreement >= min: `human-verified`.
    Anything less: `model-labeled`.
    """
    if records_total <= 0:
        return "clean"
    if human_labeled >= records_total and agreement >= min_agreement:
        return "human-verified"
    return "model-labeled"
