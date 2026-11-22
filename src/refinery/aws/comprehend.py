"""Amazon Comprehend PII detection, and general entity detection, behind the Detector port."""

from __future__ import annotations

import re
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

    def _request(self, text: str) -> Any:
        return self.client.detect_pii_entities(Text=text, LanguageCode=self.language)

    def _keep(self, entity: dict[str, Any], value: str) -> str | None:
        """The normalized type to replace this entity as, or None to leave it in the text."""
        return normalize_type(entity["Type"])

    def _call(self, text: str) -> list[dict[str, Any]]:
        for attempt in range(6):
            try:
                return cast(list[dict[str, Any]], self._request(text)["Entities"])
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
                kind = self._keep(e, piece[e["BeginOffset"] : e["EndOffset"]])
                if kind is None:
                    continue
                found.append(
                    Entity(
                        start=offset + e["BeginOffset"],
                        end=offset + e["EndOffset"],
                        type=kind,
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


_DIGIT = re.compile(r"\d")
# General entity types that name who or where, mapped to the policy's types.
_ENTITY_TYPES = {
    "ORGANIZATION": "ORGANIZATION",
    "PERSON": "PERSON",
    "LOCATION": "ADDRESS",
    "DATE": "DATE",
}


class ComprehendEntityDetector(ComprehendDetector):
    """Second scan with general entity detection (`DetectEntities`).

    PII detection has no organization type and misses identifier formats such as record,
    employee and plan numbers. General entity detection returns organizations, and it tags most
    identifiers as OTHER. An OTHER value is kept only when it contains a digit, which drops
    ordinary words; it is replaced as an account number. COMMERCIAL_ITEM, EVENT, QUANTITY and
    TITLE are not personal data and are left alone. Measured on the PoC sets in issue #25.
    """

    name = "comprehend-entities"

    def _request(self, text: str) -> Any:
        return self.client.detect_entities(Text=text, LanguageCode=self.language)

    def _keep(self, entity: dict[str, Any], value: str) -> str | None:
        kind = entity["Type"]
        if kind == "OTHER":
            return "ACCOUNT_NUMBER" if _DIGIT.search(value) else None
        return _ENTITY_TYPES.get(kind)
