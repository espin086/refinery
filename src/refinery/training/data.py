"""Pure data helpers for the training entry point (no torch, no network).

Runs inside the SageMaker training container as a sibling of train.py, and is imported
locally by unit tests. Standard library only.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

FALLBACK_LABEL = "other"

INSTRUCTION = (
    "Classify the customer message into exactly one category. "
    "Answer with the category name only.\n"
    "Categories: {categories}"
)


def load_records(directory: str | Path) -> list[dict[str, Any]]:
    """Read every exporter line from `*.jsonl.gz` (and `*.jsonl`) files under `directory`."""
    root = Path(directory)
    files = sorted([*root.rglob("*.jsonl.gz"), *root.rglob("*.jsonl")])
    records: list[dict[str, Any]] = []
    for path in files:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    return records


def first_user_text(record: dict[str, Any]) -> str:
    for message in record.get("messages", []):
        if message.get("role") == "user":
            return str(message.get("content", ""))
    return ""


def build_example(record: dict[str, Any], categories: Sequence[str]) -> dict[str, Any] | None:
    """Return a classification example, or None when the record has no label."""
    metadata = record.get("metadata") or {}
    label = metadata.get("label")
    if label is None or not str(label).strip():
        return None
    return {
        "record_id": str(metadata.get("record_id", "")),
        "instruction": INSTRUCTION.format(categories=", ".join(categories)),
        "text": first_user_text(record),
        "label": str(label).strip(),
    }


def build_examples(
    records: Iterable[dict[str, Any]], categories: Sequence[str]
) -> list[dict[str, Any]]:
    examples = (build_example(r, categories) for r in records)
    return [e for e in examples if e is not None]


def build_messages(example: dict[str, Any], include_target: bool = True) -> list[dict[str, str]]:
    """Chat messages for `tokenizer.apply_chat_template`.

    The instruction rides in the user turn (some Gemma templates reject a system role).
    """
    user = f"{example['instruction']}\n\nCustomer message:\n{example['text']}"
    messages = [{"role": "user", "content": user}]
    if include_target:
        messages.append({"role": "assistant", "content": example["label"]})
    return messages


def _bucket(record_id: str, seed: int) -> float:
    digest = hashlib.sha256(f"{seed}:{record_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def split_examples(
    examples: Sequence[dict[str, Any]], eval_fraction: float, seed: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministic split by hash of record_id (stable across runs and shard order)."""
    train: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    for example in examples:
        (held if _bucket(example["record_id"], seed) < eval_fraction else train).append(example)
    return train, held


def normalize_label(text: str, categories: Sequence[str]) -> str:
    """Map generated text to a category; `other` when nothing matches."""
    cleaned = text.strip().strip("\"'`.").lower()
    lowered = {c.lower(): c for c in categories}
    if cleaned in lowered:
        return lowered[cleaned]
    first_line = cleaned.splitlines()[0].strip().strip("\"'`.") if cleaned else ""
    if first_line in lowered:
        return lowered[first_line]
    # Earliest category mentioned in the text; longest wins on a tie at the same offset.
    hits = [(cleaned.find(k), -len(k), v) for k, v in lowered.items() if k in cleaned]
    if hits:
        return min(hits)[2]
    return FALLBACK_LABEL


def exact_match_accuracy(preds: Sequence[str], golds: Sequence[str]) -> float:
    if len(preds) != len(golds):
        raise ValueError("preds and golds differ in length")
    if not golds:
        return 0.0
    return sum(p == g for p, g in zip(preds, golds, strict=True)) / len(golds)
