"""Label ledger lines: one JSON judgment per line, append-only."""

from __future__ import annotations

from collections.abc import Iterable

from refinery.core.models import Judgment


def to_lines(judgments: Iterable[Judgment]) -> str:
    return "".join(j.model_dump_json() + "\n" for j in judgments)


def from_lines(text: str) -> list[Judgment]:
    return [Judgment.model_validate_json(line) for line in text.splitlines() if line.strip()]
