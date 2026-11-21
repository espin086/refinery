"""Cost arithmetic for the end-to-end report. Pure: usage and prices in, USD out.

Every function takes the price as an argument; the price table (src/refinery/prices.toml) is
read by ops.report, which also tags each figure estimate or actual, verified or not.
"""

from __future__ import annotations

from typing import Any

HOURS_PER_MONTH = 730.0


def token_cost(
    input_tokens: float, output_tokens: float, in_per_1m: float, out_per_1m: float
) -> float:
    return (input_tokens * in_per_1m + output_tokens * out_per_1m) / 1_000_000


def api_cost_per_million_requests(
    avg_input_tokens: float, avg_output_tokens: float, in_per_1m: float, out_per_1m: float
) -> float:
    """1M requests x avg tokens / 1M tokens x price = avg tokens x price."""
    return avg_input_tokens * in_per_1m + avg_output_tokens * out_per_1m


def gpu_cost_per_million_requests(hourly_usd: float, requests_per_second: float) -> float:
    if requests_per_second <= 0:
        raise ValueError("throughput must be positive")
    return hourly_usd / (requests_per_second * 3600.0) * 1_000_000


def always_on_monthly(hourly_usd: float, hours: float = HOURS_PER_MONTH) -> float:
    return hourly_usd * hours


def gpu_monthly(hourly_usd: float, requests_per_second: float, volume: float) -> float:
    """Pay-as-you-run GPU: only the hours needed to serve `volume` requests."""
    return gpu_cost_per_million_requests(hourly_usd, requests_per_second) * volume / 1_000_000


def api_monthly(per_million_usd: float, volume: float) -> float:
    return per_million_usd * volume / 1_000_000


def break_even_volume(fixed_monthly_usd: float, api_per_million_usd: float) -> float | None:
    """Requests per month above which an always-on GPU costs less than the per-request API."""
    if api_per_million_usd <= 0:
        return None
    return fixed_monthly_usd / api_per_million_usd * 1_000_000


def savings(baseline_usd: float, ours_usd: float) -> dict[str, Any]:
    diff = baseline_usd - ours_usd
    return {
        "usd": diff,
        "percent": (diff / baseline_usd * 100.0) if baseline_usd else 0.0,
    }


def training_cost(billable_seconds: float, instance_hourly_usd: float) -> float:
    return billable_seconds / 3600.0 * instance_hourly_usd


def spot_savings_percent(training_seconds: float, billable_seconds: float) -> float:
    """SageMaker bills fewer seconds than it trains on Spot; the gap is the discount."""
    if not training_seconds:
        return 0.0
    return max(0.0, (1 - billable_seconds / training_seconds) * 100.0)


def comprehend_cost(characters: float, per_100_chars_usd: float) -> float:
    return characters / 100.0 * per_100_chars_usd


def groundtruth_cost(objects: float, per_object_usd: float) -> float:
    return objects * per_object_usd


def crowd_cost(judgments: float, per_judgment_usd: float) -> float:
    return judgments * per_judgment_usd


def lambda_cost(gb_seconds: float, per_gb_second_usd: float) -> float:
    return gb_seconds * per_gb_second_usd


def stepfunctions_cost(transitions: float, per_transition_usd: float) -> float:
    return transitions * per_transition_usd


def s3_cost(gb: float, months: float, per_gb_month_usd: float) -> float:
    return gb * months * per_gb_month_usd


def deployment_cost(minutes: float, hourly_usd: float) -> float:
    return minutes / 60.0 * hourly_usd
