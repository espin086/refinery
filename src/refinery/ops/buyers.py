"""Buyers and the licenses that let them download published versions."""

from __future__ import annotations

import os
import time
from typing import Any, cast

from refinery.core.ids import new_id
from refinery.core.publish import is_valid_version
from refinery.dataset_types import registry
from refinery.ops import _data
from refinery.ops._guard import Refused
from refinery.ops.context import Context


def add_buyer(ctx: Context, name: str) -> dict[str, Any]:
    name = (name or "").strip()
    if not name:
        raise Refused("a buyer needs a name")
    if ctx.dry_run:
        return {"dry_run": True, "name": name}
    ctl = _data.control(ctx)
    bid = new_id("buy", os.urandom(10), int(time.time() * 1000))
    ctl.put_buyer(bid, name)
    return {"buyer_id": bid, "name": name}


def get_buyer(ctx: Context, buyer_id: str) -> dict[str, Any]:
    item = _data.control(ctx).table.get_item(Key={"pk": f"BUYER#{buyer_id}", "sk": "PROFILE"})
    if "Item" not in item:
        raise Refused(f"unknown buyer {buyer_id}")
    return cast(dict[str, Any], item["Item"])


def add_license(
    ctx: Context,
    buyer_id: str,
    dataset_type: str,
    versions: str | list[str] = "*",
    uses: tuple[str, ...] | list[str] = ("training",),
    expires: Any = None,
) -> dict[str, Any]:
    get_buyer(ctx, buyer_id)
    if dataset_type not in registry.names():
        raise Refused(
            f"unknown dataset type {dataset_type!r}; known: {', '.join(registry.names())}"
        )
    if isinstance(versions, str):
        versions = (
            "*" if versions.strip() in {"*", ""} else [v.strip() for v in versions.split(",")]
        )
    if versions != "*":
        bad = [v for v in versions if not is_valid_version(v)]
        if bad:
            raise Refused(f"invalid version(s) {', '.join(bad)}; versions look like 2026.12.1")
    uses = [u for u in uses if u]
    if not uses:
        raise Refused("a license needs at least one --use")
    if ctx.dry_run:
        return {"dry_run": True, "buyer_id": buyer_id}
    _data.control(ctx).put_license(buyer_id, dataset_type, versions, list(uses), expires)
    return {
        "buyer_id": buyer_id,
        "dataset_type": dataset_type,
        "versions": versions,
        "uses": list(uses),
    }
