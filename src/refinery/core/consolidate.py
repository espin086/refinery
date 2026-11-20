"""Merge model and human judgments into one label per record."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from refinery.core.models import Judgment

PII_FLAG_VALUE = "__pii__"


def _group(judgments: list[Judgment], task: str) -> dict[str, list[Judgment]]:
    by: dict[str, list[Judgment]] = defaultdict(list)
    for j in judgments:
        if j.task == task:
            by[j.record_id].append(j)
    return by


def consolidate(judgments: list[Judgment], task: str) -> dict[str, dict[str, Any]]:
    """One result per record_id.

    Majority of human votes wins. A tie is broken by the model value if it is among the tied
    values, then lexically. With no human vote the model value stands (agreement 1.0).
    A human judgment with `PII_FLAG_VALUE` flags the record and is not a vote.
    """
    out: dict[str, dict[str, Any]] = {}
    for rid, js in _group(judgments, task).items():
        humans = [j for j in js if j.source == "human"]
        pii = any(j.value == PII_FLAG_VALUE for j in humans)
        votes = [j.value for j in humans if j.value != PII_FLAG_VALUE]
        models = sorted((j for j in js if j.source == "model"), key=lambda j: j.at)
        model_value = models[-1].value if models else None
        value: str | None
        if votes:
            counts = Counter(votes)
            top = max(counts.values())
            tied = sorted(v for v, c in counts.items() if c == top)
            value = model_value if model_value in tied else tied[0]
            agreement = counts[value] / len(votes)
        else:
            value = model_value
            agreement = 1.0
        out[rid] = {
            "value": value,
            "agreement": agreement,
            "human_votes": len(votes),
            "model_value": model_value,
            "tiers": sorted({j.tier for j in js}),
            "pii_flag": pii,
        }
    return out


def tier_stats(
    judgments: list[Judgment], task: str, truth: dict[str, str] | None = None
) -> dict[str, Any]:
    """Per tier: records, judgments, agreement with the model, accuracy against truth."""
    by_rec = _group(judgments, task)
    model_val: dict[str, str] = {}
    for rid, js in by_rec.items():
        ms = sorted((j for j in js if j.source == "model"), key=lambda j: j.at)
        if ms:
            model_val[rid] = ms[-1].value
    acc: dict[str, dict[str, Any]] = {}
    for rid, js in by_rec.items():
        for j in js:
            if j.value == PII_FLAG_VALUE:
                continue
            a = acc.setdefault(
                j.tier,
                {
                    "records": set(),
                    "judgments": 0,
                    "agree": 0,
                    "agree_n": 0,
                    "correct": 0,
                    "truth_n": 0,
                },
            )
            a["records"].add(rid)
            a["judgments"] += 1
            if rid in model_val:
                a["agree_n"] += 1
                a["agree"] += j.value == model_val[rid]
            if truth is not None and rid in truth:
                a["truth_n"] += 1
                a["correct"] += j.value == truth[rid]
    result: dict[str, dict[str, Any]] = {}
    for tier, a in acc.items():
        r = {
            "records": len(a["records"]),
            "judgments": a["judgments"],
            "agreement_with_model": a["agree"] / a["agree_n"] if a["agree_n"] else None,
        }
        if truth is not None:
            r["accuracy"] = a["correct"] / a["truth_n"] if a["truth_n"] else None
        result[tier] = r
    return result
