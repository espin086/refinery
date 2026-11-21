"""Dataset-type plugin registry.

A plugin supplies everything type-specific: parsers per source, how to read and write the free
text of a record, the de-identification policy, the labeling task and the export shape. Core
code never branches on a dataset type name.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any

from refinery.core.consolidate import PII_FLAG_VALUE
from refinery.core.models import Record, Span

PII_OPTION = "This contains personal information"


@dataclass(frozen=True)
class ParseContext:
    supplier_id: str
    run_id: str
    grant_id: str
    uses: list[str]
    source: str
    index: int

    @property
    def record_id(self) -> str:
        return f"{self.run_id}-{self.index:07d}"

    @property
    def rights(self) -> dict[str, Any]:
        return {"grant_id": self.grant_id, "uses": list(self.uses)}


@dataclass(frozen=True)
class DeidPolicy:
    mode: str = "surrogate"
    replace_types: frozenset[str] = frozenset()
    drop_types: frozenset[str] = frozenset()
    name: str = "default"


Parser = Callable[[dict[str, Any], ParseContext], tuple[Record, list[Span]]]


@dataclass(frozen=True)
class DatasetType:
    name: str
    schema_version: int
    parsers: Mapping[str, Parser]
    get_texts: Callable[[Record], list[str]]
    set_texts: Callable[[Record, list[str]], Record]
    policy: DeidPolicy
    task: str
    categories: tuple[str, ...]
    prelabel_prompt: Callable[[str], str]
    parse_model_output: Callable[[str], tuple[str, float]]
    gt_template: Callable[[tuple[str, ...]], str]
    excerpt: Callable[[Record], str]
    export: Callable[[Record], dict[str, Any]]
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        missing = [
            k
            for k in (
                "name",
                "parsers",
                "get_texts",
                "set_texts",
                "policy",
                "task",
                "categories",
                "prelabel_prompt",
                "parse_model_output",
                "gt_template",
                "excerpt",
                "export",
            )
            if not getattr(self, k)
        ]
        if missing:
            raise ValueError(f"dataset type {self.name or '?'} is missing: {', '.join(missing)}")


_REGISTRY: dict[str, DatasetType] = {}
_BUILTIN = ("support_tickets", "business_documents")


def register(dt: DatasetType) -> DatasetType:
    _REGISTRY[dt.name] = dt
    return dt


def _load() -> None:
    for mod in _BUILTIN:
        import_module(f"refinery.dataset_types.{mod}")


def get(name: str) -> DatasetType:
    if name not in _REGISTRY:
        _load()
    try:
        return _REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown dataset type {name!r}; known: {names()}") from None


def names() -> list[str]:
    _load()
    return sorted(_REGISTRY)


def map_gt_label(label: str) -> str:
    """Translate a Ground Truth answer into a ledger value (the PII option becomes the flag)."""
    return PII_FLAG_VALUE if label == PII_OPTION else label
