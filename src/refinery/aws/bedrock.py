"""Bedrock pre-labeler: one Converse call per text (PoC deviation 6, on demand)."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from botocore.exceptions import ClientError

from refinery.dataset_types import _common

STUB_MODEL_ID = "stub"
_RETRYABLE = {
    "ThrottlingException",
    "ServiceUnavailableException",
    "ModelNotReadyException",
    "InternalServerException",
}
MAX_ATTEMPTS = 6
_sleep: Callable[[float], None] = time.sleep

PromptFn = Callable[[str], str]
ParseFn = Callable[[str], tuple[str, float]]


class StubPreLabeler:
    """Deterministic keyword rules over the category names, for local tests."""

    def label(
        self,
        texts: Sequence[str],
        categories: Sequence[str],
        prompt_fn: PromptFn | None = None,
        parse_fn: ParseFn | None = None,
    ) -> list[tuple[str, float]]:
        return [self._one(t, categories) for t in texts]

    @staticmethod
    def _one(text: str, categories: Sequence[str]) -> tuple[str, float]:
        low = (text or "").lower()
        best, best_hits = "", 0
        for cat in categories:
            if cat == "other":
                continue
            words = [w for w in re.split(r"[-_\s]+", cat.lower()) if w]
            hits = sum(low.count(w) for w in words)
            if hits > best_hits:
                best, best_hits = cat, hits
        if best:
            return best, min(0.95, 0.6 + 0.1 * best_hits)
        return ("other" if "other" in categories else categories[0]), 0.3


class BedrockPreLabeler:
    """Implements `core.ports.PreLabeler` with `bedrock-runtime.converse`."""

    def __init__(self, session: Any, model_id: str, max_workers: int = 4) -> None:
        if not model_id:
            raise ValueError("model_id is required (REFINERY_PRELABEL_MODEL_ID)")
        self.model_id = model_id
        self.max_workers = max(1, max_workers)
        self._stub = StubPreLabeler() if model_id == STUB_MODEL_ID else None
        self._client = None if self._stub else session.client("bedrock-runtime")

    def label(
        self,
        texts: Sequence[str],
        categories: Sequence[str],
        prompt_fn: PromptFn | None = None,
        parse_fn: ParseFn | None = None,
    ) -> list[tuple[str, float]]:
        if self._stub:
            return self._stub.label(texts, categories)
        cats = tuple(categories)
        prompt = prompt_fn or (lambda t: _common.prelabel_prompt("Classify this text.", cats, t))
        parse = parse_fn or (lambda s: _common.parse_model_label(s, cats))
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            return list(pool.map(lambda t: parse(self._converse(prompt(t))), texts))

    def _converse(self, prompt: str) -> str:
        for attempt in range(MAX_ATTEMPTS):
            try:
                resp = self._client.converse(  # type: ignore[union-attr]
                    modelId=self.model_id,
                    messages=[{"role": "user", "content": [{"text": prompt}]}],
                    inferenceConfig={"temperature": 0, "maxTokens": 64},
                )
                parts = resp["output"]["message"]["content"]
                return "".join(p.get("text", "") for p in parts)
            except ClientError as e:
                code = e.response.get("Error", {}).get("Code", "")
                if code not in _RETRYABLE or attempt == MAX_ATTEMPTS - 1:
                    raise
                _sleep(min(20.0, 0.5 * 2**attempt))
        raise RuntimeError("unreachable")
