"""Ports owned by core. Adapters in refinery.aws implement them."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from refinery.core.models import Entity, Grant, Judgment


class Detector(Protocol):
    name: str

    def detect(self, texts: Sequence[str]) -> list[list[Entity]]: ...


class PreLabeler(Protocol):
    def label(self, texts: Sequence[str], categories: Sequence[str]) -> list[tuple[str, float]]: ...


class GrantLedger(Protocol):
    def active_grant(self, supplier_id: str, use: str) -> Grant | None: ...


class LabelStore(Protocol):
    def append(self, judgments: Iterable[Judgment]) -> str: ...
