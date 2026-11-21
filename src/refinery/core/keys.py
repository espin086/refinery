"""Object keys. The ONLY place a storage key is built (tenant isolation layer 1, ADR 0015)."""

from __future__ import annotations

import re
from enum import StrEnum

from refinery.core.ids import is_valid


class Zone(StrEnum):
    QUARANTINE = "quarantine"
    CLEAN = "clean"
    LABELED = "labeled"
    DATASETS = "datasets"
    ARTIFACTS = "artifacts"


SUPPLIER_ZONES = (Zone.QUARANTINE, Zone.CLEAN, Zone.LABELED, Zone.ARTIFACTS)
_PART = re.compile(r"[A-Za-z0-9._=-]{1,200}")
_TYPE = re.compile(r"[a-z][a-z0-9-]{1,40}")
_VERSION = re.compile(r"\d{4}\.\d{2}\.\d+")


class KeyError_(ValueError):  # noqa: N801,N818 (public name used across the codebase)
    """Raised for any key part that could escape its tenant prefix."""


def _check_part(part: str) -> str:
    if not _PART.fullmatch(part) or part in {".", ".."} or ".." in part:
        raise KeyError_(f"invalid key part {part!r}")
    return part


def supplier_prefix(supplier_id: str) -> str:
    if not is_valid(supplier_id, "sup"):
        raise KeyError_(f"invalid supplier id {supplier_id!r}")
    return f"{supplier_id}/"


def object_key(zone: Zone | str, supplier_id: str, run_id: str, *parts: str) -> str:
    """`<supplier_id>/<run_id>/<parts...>` for the supplier zones; the bucket names the zone."""
    zone = Zone(zone)
    if zone is Zone.DATASETS:
        raise KeyError_("datasets zone keys come from dataset_key()")
    if not (is_valid(run_id, "run") or is_valid(run_id, "trn")):
        raise KeyError_(f"invalid run id {run_id!r}")
    if not parts:
        raise KeyError_("a key needs at least one part after the run id")
    return supplier_prefix(supplier_id) + "/".join([run_id, *(_check_part(p) for p in parts)])


def dataset_key(dataset_type: str, version: str, *parts: str) -> str:
    if not _TYPE.fullmatch(dataset_type):
        raise KeyError_(f"invalid dataset type {dataset_type!r}")
    if not _VERSION.fullmatch(version):
        raise KeyError_(f"invalid version {version!r}")
    return "/".join([dataset_type, version, *(_check_part(p) for p in parts)])


def shard_name(index: int) -> str:
    if index < 0:
        raise KeyError_("shard index must be >= 0")
    return f"{index:05d}.jsonl.gz"
