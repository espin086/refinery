"""Split records into size-bounded shards and (de)serialize them as gzip JSONL."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable, Iterator
from typing import Any


def _size(item: dict[str, Any]) -> int:
    return len(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode()) + 1


def shard(items: Iterable[dict[str, Any]], max_bytes: int) -> Iterator[list[dict[str, Any]]]:
    """Yield lists whose serialized size stays under `max_bytes`; never yields an empty list.

    An item larger than `max_bytes` becomes a shard by itself.
    """
    cur: list[dict[str, Any]] = []
    total = 0
    for item in items:
        n = _size(item)
        if cur and total + n > max_bytes:
            yield cur
            cur, total = [], 0
        cur.append(item)
        total += n
    if cur:
        yield cur


def to_jsonl_gz(items: list[dict[str, Any]]) -> bytes:
    body = "".join(json.dumps(i, ensure_ascii=False, separators=(",", ":")) + "\n" for i in items)
    return gzip.compress(body.encode("utf-8"), mtime=0)


def from_jsonl_gz(data: bytes) -> list[dict[str, Any]]:
    text = gzip.decompress(data).decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]
