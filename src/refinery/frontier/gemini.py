"""Gemini API client for the frontier comparison (CONTRACTS section 17).

Key: secret `gemini_api_key`, sent in the `x-goog-api-key` header, never in the URL or logs.
Google's docs now also show an Interactions API (`.../v1beta/interactions`); this client uses
`generateContent`, and the endpoint is a setting in `prices.toml` so it can be changed.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class GeminiError(RuntimeError):
    pass


def build_request(
    api_key: str,
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    endpoint: str = DEFAULT_ENDPOINT,
    max_output_tokens: int = 64,
) -> urllib.request.Request:
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": max_output_tokens},
    }
    return urllib.request.Request(  # noqa: S310 - https endpoint from settings
        endpoint.format(model=model),
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )


def parse_response(payload: dict[str, Any]) -> dict[str, Any]:
    cands = payload.get("candidates") or []
    if not cands:
        raise GeminiError(f"no candidates in response: {json.dumps(payload)[:200]}")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts)
    usage = payload.get("usageMetadata") or {}
    return {
        "text": text,
        "input_tokens": int(usage.get("promptTokenCount", 0)),
        "output_tokens": int(usage.get("candidatesTokenCount", 0)),
    }


def generate(
    api_key: str,
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    endpoint: str = DEFAULT_ENDPOINT,
    opener: Callable[..., Any] = urllib.request.urlopen,
    retries: int = 3,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """One request. Returns text, input_tokens, output_tokens, latency_ms."""
    req = build_request(api_key, prompt, model=model, endpoint=endpoint)
    for attempt in range(retries):
        t0 = clock()
        try:
            with opener(req, timeout=60) as resp:
                payload = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 503) and attempt < retries - 1:
                sleep(2.0**attempt)
                continue
            raise GeminiError(f"Gemini HTTP {exc.code}") from exc  # body may echo the prompt
        out = parse_response(payload)
        out["latency_ms"] = (clock() - t0) * 1000.0
        return out
    raise GeminiError("unreachable")
