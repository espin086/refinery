"""Precision, recall and accuracy of a cleaning run, from the files the pipeline wrote.

The pipeline stores recall only. This script recovers what was replaced by comparing each
original record (quarantine shard) with its cleaned copy (clean shard), then scores that against
the ground-truth spans (quarantine truth shard). Nothing is sent to a detector, so it costs nothing
to run again.

Usage:
    python scripts/poc_quality_report.py <dir>/quarantine/<sup>/<run> <dir>/clean/<sup>/<run> ...

Each pair is one run: the run's folder synced from the quarantine bucket (shards/, truth/) and
from the clean bucket (shards/). Prints one JSON object.

How a replacement is recovered: both texts are split on whitespace and aligned with difflib. A
token of the original that does not survive into the cleaned text counts as replaced. This is
token-level, so a replacement that covers part of a token counts for the whole token.
"""

from __future__ import annotations

import difflib
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from refinery.core.models import Record
from refinery.core.recall import DEFAULT_IGNORE
from refinery.dataset_types import registry

_TOKEN = re.compile(r"\S+")
# `refinery poc prepare` adds one canary sentence per record. It is a tenant-isolation marker,
# not personal data and not in the truth, so it is counted on its own and kept out of precision.
_CANARY = re.compile(r"CANARY-[A-Z]-[0-9a-f]{6,}")
_SHAPES = (
    ("placeholder", re.compile(r"^\W*\[[A-Z_]+\]\W*$")),
    ("number", re.compile(r"^\W*[\d][\d.,:/\-]*\W*$")),
    ("mixed letters and digits", re.compile(r"(?=.*\d)(?=.*[A-Za-z])")),
    ("capitalized word", re.compile(r"^\W*[A-Z][a-z]+")),
)


def _rows(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in sorted(path.glob("*.jsonl.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            out.extend(json.loads(line) for line in fh if line.strip())
    return out


def _tokens(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group()) for m in _TOKEN.finditer(text)]


def replaced_tokens(original: str, cleaned: str) -> list[bool]:
    """For each whitespace token of `original`: was it replaced in `cleaned`?"""
    a = [t[2] for t in _tokens(original)]
    b = [t[2] for t in _tokens(cleaned)]
    gone = [False] * len(a)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, _j1, _j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            for i in range(i1, i2):
                gone[i] = True
    return gone


def _shape(token: str) -> str:
    for name, rx in _SHAPES:
        if rx.search(token):
            return name
    return "other word"


def score_run(quarantine: Path, clean: Path) -> dict[str, Any]:
    originals = {r["record_id"]: r for r in _rows(quarantine / "shards")}
    cleaned = {r["record_id"]: r for r in _rows(clean / "shards")}
    truth = {t["record_id"]: t["spans"] for t in _rows(quarantine / "truth")}
    tp = fp = fn = tn = 0
    span_truth = span_caught = 0
    by_label: dict[str, list[int]] = {}
    fp_shapes: Counter[str] = Counter()
    by_source: dict[str, list[int]] = {}
    chars = canaries = canaries_replaced = 0
    for rid, spans in truth.items():
        if rid not in cleaned:
            continue
        dt = registry.get(originals[rid]["dataset_type"])
        text = dt.get_texts(Record(**originals[rid]))[0]
        out = dt.get_texts(Record(**cleaned[rid]))[0]
        chars += len(text)
        toks = _tokens(text)
        gone = replaced_tokens(text, out)
        pii = [False] * len(toks)
        neutral = [False] * len(toks)
        src = by_source.setdefault(originals[rid].get("source", "?"), [0, 0, 0])
        for sp in spans:
            s, e, label = sp["start"], sp["end"], sp["label"]
            if e <= s:
                continue
            idx = [i for i, (ts, te, _) in enumerate(toks) if ts < e and te > s]
            if label in DEFAULT_IGNORE:
                for i in idx:
                    neutral[i] = True
                continue
            for i in idx:
                pii[i] = True
            # same rule as core.recall.score: caught when at least half the span is covered
            covered = sum(min(toks[i][1], e) - max(toks[i][0], s) for i in idx if gone[i])
            hit = covered / (e - s) >= 0.5
            b = by_label.setdefault(label, [0, 0])
            b[0] += 1
            b[1] += int(hit)
            span_truth += 1
            span_caught += int(hit)
        for i, (_, _, tok) in enumerate(toks):
            if _CANARY.search(tok) and not pii[i]:
                canaries += 1
                canaries_replaced += int(gone[i])
                continue
            if neutral[i] and not pii[i]:
                continue  # attribute labels the gate ignores: neither right nor wrong
            if pii[i] and gone[i]:
                tp += 1
                src[0] += 1
            elif pii[i]:
                fn += 1
                src[2] += 1
            elif gone[i]:
                fp += 1
                src[1] += 1
                fp_shapes[_shape(tok)] += 1
            else:
                tn += 1
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    return {
        "records_scored": sum(1 for r in truth if r in cleaned),
        "records_total": len(originals),
        "chars_scored": chars,
        "span_recall": {
            "truth": span_truth,
            "caught": span_caught,
            "recall": span_caught / span_truth if span_truth else 1.0,
        },
        "token": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "accuracy": (tp + tn) / (tp + fp + fn + tn) if tp + fp + fn + tn else 1.0,
        },
        "by_source": {
            k: {
                "tp": v[0],
                "fp": v[1],
                "fn": v[2],
                "precision": v[0] / (v[0] + v[1]) if v[0] + v[1] else 1.0,
                "recall": v[0] / (v[0] + v[2]) if v[0] + v[2] else 1.0,
            }
            for k, v in sorted(by_source.items())
        },
        "false_positive_shapes": dict(fp_shapes.most_common()),
        "canary_tokens": {"total": canaries, "replaced": canaries_replaced},
        "by_label": {
            k: {"truth": v[0], "caught": v[1], "missed": v[0] - v[1], "recall": v[1] / v[0]}
            for k, v in sorted(by_label.items(), key=lambda kv: kv[1][1] - kv[1][0])
        },
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2 or len(argv) % 2:
        print(__doc__)
        return 2
    out = {}
    for q, c in zip(argv[0::2], argv[1::2], strict=True):
        out[Path(q).name] = score_run(Path(q), Path(c))
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
