"""Score de-identification recall against ground-truth spans, and search for leaks.

DEFAULT_IGNORE holds truth labels that are attributes, not personal identifiers: a detector is
not expected to find them and missing them does not leak who someone is. It is deliberately
small. Everything else in Nemotron-PII (names, contact data, ids, dates, addresses, secrets)
counts.
"""

from __future__ import annotations

import re
from typing import Any, cast

from refinery.core.models import Entity, Span

DEFAULT_IGNORE: frozenset[str] = frozenset(
    {
        "occupation",
        "employment_status",
        "education_level",
        "language",
        "gender",
        "blood_type",
        "time",
    }
)


def _merged(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def _covered(start: int, end: int, merged: list[tuple[int, int]]) -> int:
    total = 0
    for s, e in merged:
        if e <= start:
            continue
        if s >= end:
            break
        total += min(e, end) - max(s, start)
    return total


def score(
    text: str,
    truth: list[Span],
    found: list[Entity],
    min_overlap: float = 0.5,
    ignore_labels: frozenset[str] = DEFAULT_IGNORE,
) -> dict[str, Any]:
    """Recall of `found` against `truth`. A truth span is caught when enough of it is covered."""
    merged = _merged([(f.start, f.end) for f in found])
    by_label: dict[str, dict[str, Any]] = {}
    n = caught = 0
    for sp in truth:
        if sp.label in ignore_labels or sp.end <= sp.start:
            continue
        hit = _covered(sp.start, sp.end, merged) / (sp.end - sp.start) >= min_overlap
        b = by_label.setdefault(sp.label, {"truth": 0, "caught": 0})
        b["truth"] += 1
        n += 1
        if hit:
            b["caught"] += 1
            caught += 1
    for b in by_label.values():
        b["recall"] = b["caught"] / b["truth"] if b["truth"] else 1.0
    return {
        "truth": n,
        "caught": caught,
        "recall": caught / n if n else 1.0,
        "by_label": by_label,
        "found": len(found),
    }


def combine(scores: list[dict[str, Any]]) -> dict[str, Any]:
    """Micro-average: sum the counts, then divide."""
    n = sum(s["truth"] for s in scores)
    c = sum(s["caught"] for s in scores)
    by: dict[str, dict[str, Any]] = {}
    for s in scores:
        for label, b in s.get("by_label", {}).items():
            t = by.setdefault(label, {"truth": 0, "caught": 0})
            t["truth"] += b["truth"]
            t["caught"] += b["caught"]
    for b in by.values():
        b["recall"] = b["caught"] / b["truth"] if b["truth"] else 1.0
    return {
        "truth": n,
        "caught": c,
        "recall": c / n if n else 1.0,
        "by_label": by,
        "found": sum(s.get("found", 0) for s in scores),
    }


def gate(summary: dict[str, Any], threshold: float) -> bool:
    return cast(bool, summary.get("recall", 0.0) >= threshold)


def _canon(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def leak_search(clean_texts: list[str], originals: list[str], min_len: int = 4) -> int:
    """Count original values still present (case-insensitive) in the cleaned texts."""
    blob = "\n".join(_canon(t) for t in clean_texts)
    leaks = 0
    for o in originals:
        c = _canon(o)
        if len(c) >= min_len and c in blob:
            leaks += 1
    return leaks
