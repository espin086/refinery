"""Scoring for classification evaluations. Pure: lists in, numbers out."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from typing import Any, cast


def accuracy(preds: Sequence[str], golds: Sequence[str]) -> float:
    if len(preds) != len(golds):
        raise ValueError("preds and golds differ in length")
    if not golds:
        return 0.0
    return sum(p == g for p, g in zip(preds, golds, strict=True)) / len(golds)


def labels_of(preds: Sequence[str], golds: Sequence[str]) -> list[str]:
    return sorted(set(preds) | set(golds))


def confusion_matrix(
    preds: Sequence[str], golds: Sequence[str], labels: Sequence[str] | None = None
) -> dict[str, Any]:
    """`matrix[i][j]` counts records whose gold is labels[i] and prediction is labels[j]."""
    labs = list(labels) if labels is not None else labels_of(preds, golds)
    idx = {label: i for i, label in enumerate(labs)}
    m = [[0] * len(labs) for _ in labs]
    for p, g in zip(preds, golds, strict=True):
        if p in idx and g in idx:
            m[idx[g]][idx[p]] += 1
    return {"labels": labs, "matrix": m}


def per_category(preds: Sequence[str], golds: Sequence[str]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for label in labels_of(preds, golds):
        tp = sum(p == label and g == label for p, g in zip(preds, golds, strict=True))
        fp = sum(p == label and g != label for p, g in zip(preds, golds, strict=True))
        fn = sum(p != label and g == label for p, g in zip(preds, golds, strict=True))
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[label] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    return out


def macro_f1(preds: Sequence[str], golds: Sequence[str]) -> float:
    """Mean F1 over the labels that appear in the gold set."""
    stats = per_category(preds, golds)
    gold_labels = [label for label, s in stats.items() if s["support"] > 0]
    if not gold_labels:
        return 0.0
    return cast(float, sum(stats[label]["f1"] for label in gold_labels) / len(gold_labels))


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile, q in 0..100."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return float(ordered[rank - 1])


def latency_stats(latencies_ms: Sequence[float]) -> dict[str, Any]:
    return {
        "p50_ms": percentile(latencies_ms, 50),
        "p95_ms": percentile(latencies_ms, 95),
        "p99_ms": percentile(latencies_ms, 99),
        "mean_ms": (sum(latencies_ms) / len(latencies_ms)) if latencies_ms else 0.0,
    }


def token_totals(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    tin = sum(int(r.get("input_tokens") or 0) for r in rows)
    tout = sum(int(r.get("output_tokens") or 0) for r in rows)
    return {
        "requests": n,
        "input_tokens": tin,
        "output_tokens": tout,
        "avg_input_tokens": tin / n if n else 0.0,
        "avg_output_tokens": tout / n if n else 0.0,
    }


def summarize(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Rows carry `gold`, `pred`, `latency_ms`, `input_tokens`, `output_tokens`, `error`."""
    ok = [r for r in rows if not r.get("error")]
    golds = [r["gold"] for r in ok]
    preds = [r["pred"] for r in ok]
    wall = sum(float(r.get("latency_ms") or 0.0) for r in ok) / 1000.0
    out = {
        "records": len(rows),
        "errors": len(rows) - len(ok),
        "accuracy": accuracy(preds, golds),
        "macro_f1": macro_f1(preds, golds) if ok else 0.0,
        "confusion": confusion_matrix(preds, golds) if ok else {"labels": [], "matrix": []},
        "per_category": per_category(preds, golds) if ok else {},
        "latency": latency_stats([float(r.get("latency_ms") or 0.0) for r in ok]),
        "tokens": token_totals(ok),
        "sequential_rps": (len(ok) / wall) if wall > 0 else 0.0,
    }
    out["gold_distribution"] = dict(Counter(golds))
    return out
