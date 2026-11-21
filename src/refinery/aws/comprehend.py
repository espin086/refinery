"""Amazon Comprehend PII detection behind the Detector port."""

from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

import boto3
from botocore.exceptions import ClientError

from refinery.core.detectors.chain import normalize_type
from refinery.core.models import Entity

MAX_BYTES = 100_000
_CHUNK_BYTES = 90_000
_THROTTLE = {
    "ThrottlingException",
    "TooManyRequestsException",
    "ProvisionedThroughputExceededException",
}


def chunk_text(text: str, limit: int = _CHUNK_BYTES) -> list[tuple[int, str]]:
    """Split into (character offset, piece) with each piece under `limit` UTF-8 bytes."""
    if len(text.encode("utf-8")) <= MAX_BYTES:
        return [(0, text)]
    out: list[tuple[int, str]] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + limit)  # characters; shrink until bytes fit
        while len(text[start:end].encode("utf-8")) > limit:
            end = start + (end - start) * 9 // 10
        if end < len(text):
            cut = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
            if cut > start:
                end = cut + 1
        out.append((start, text[start:end]))
        start = end
    return out


class ComprehendDetector:
    name = "comprehend"

    def __init__(
        self,
        session: boto3.Session | None = None,
        language: str = "en",
        client: Any = None,
        workers: int = 8,
        sleep: Any = time.sleep,
    ) -> None:
        self.client = client or (session or boto3.Session()).client("comprehend")
        self.language = language
        self.workers = workers
        self._sleep = sleep

    def _call(self, text: str) -> list[dict[str, Any]]:
        for attempt in range(6):
            try:
                return cast(
                    list[dict[str, Any]],
                    self.client.detect_pii_entities(Text=text, LanguageCode=self.language)[
                        "Entities"
                    ],
                )
            except ClientError as e:
                if e.response["Error"]["Code"] in _THROTTLE and attempt < 5:
                    self._sleep(min(8.0, 0.25 * 2**attempt))
                    continue
                raise
        return []

    def _one(self, text: str) -> list[Entity]:
        if not text.strip():
            return []
        found: list[Entity] = []
        for offset, piece in chunk_text(text):
            for e in self._call(piece):
                found.append(
                    Entity(
                        start=offset + e["BeginOffset"],
                        end=offset + e["EndOffset"],
                        type=normalize_type(e["Type"]),
                        score=float(e.get("Score", 1.0)),
                        detector=self.name,
                    )
                )
        return found

    def detect(self, texts: Sequence[str]) -> list[list[Entity]]:
        if len(texts) <= 1:
            return [self._one(t) for t in texts]
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(self._one, texts))
