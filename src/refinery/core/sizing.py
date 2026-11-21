"""Throughput arithmetic for de-identification sizing."""

from __future__ import annotations

import math


def workers_needed(chars: int, rate_cps: float, seconds: float) -> int:
    """Workers to process `chars` in `seconds` at `rate_cps` characters/second each."""
    if rate_cps <= 0 or seconds <= 0:
        raise ValueError("rate and seconds must be positive")
    return max(1, math.ceil(chars / (rate_cps * seconds)))


def eta_seconds(chars: int, rate_cps: float, workers: int) -> float:
    if rate_cps <= 0 or workers <= 0:
        raise ValueError("rate and workers must be positive")
    return chars / (rate_cps * workers)


def shard_bytes(rate_cps: float, target_seconds: float = 300, cap: int = 4_000_000) -> int:
    """Shard size so one worker finishes a shard in about `target_seconds`, capped."""
    if rate_cps <= 0 or target_seconds <= 0:
        raise ValueError("rate and target must be positive")
    return max(1, min(cap, int(rate_cps * target_seconds)))
