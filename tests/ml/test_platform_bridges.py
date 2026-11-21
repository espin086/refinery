"""Every bridge in ops/_platform calls the platform function named in CONTRACTS section 21."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from refinery.ops import _platform

CTX = object()

# bridge name -> (platform module, function, positional args after ctx or as given)
CASES: list[tuple[str, str, str, tuple[Any, ...], dict[str, Any]]] = [
    ("infra_up", "infra", "up", (CTX, ["training"]), {"budget": 1}),
    ("infra_down", "infra", "down", (CTX, ["training"]), {"stop_running": True}),
    ("infra_status", "infra", "status", (CTX,), {}),
    (
        "datasets_export",
        "datasets",
        "export",
        (CTX, "support-tickets", "2026.12.1"),
        {"split": "eval"},
    ),
    (
        "datasets_publish",
        "datasets",
        "publish",
        (CTX, "support-tickets", "2026.12.1", ["run_x"]),
        {},
    ),
    ("add_supplier", "suppliers", "add_supplier", (CTX, "Acme", None), {}),
    ("add_grant", "grants", "add_grant", (CTX, "sup_x", ["training"], "a.txt"), {"pooling": True}),
    ("create_intake", "intake", "create_intake", (CTX, "sup_x", "support-tickets"), {"max_gb": 1}),
    ("upload_via_link", "intake", "upload_via_link", ("https://x/u/t", ["f.jsonl"]), {}),
    ("runs_wait", "runs", "wait", (CTX, "run_x", ("prelabeled",)), {"timeout_s": 5}),
    ("runs_status", "runs", "status", (CTX, "run_x"), {}),
    ("label_verify", "labeling", "verify", (CTX, "run_x"), {"workforce": "private"}),
    ("label_wait", "labeling", "wait_job", (CTX, "job_x", 10), {}),
    ("label_consolidate", "labeling", "consolidate", (CTX, "run_x"), {}),
    ("review_approve", "review", "approve", (CTX, "run_x", "Supplier"), {}),
]


@pytest.mark.parametrize(
    ("bridge", "module", "func", "args", "kwargs"), CASES, ids=[c[0] for c in CASES]
)
def test_bridge_calls_platform_function(monkeypatch, bridge, module, func, args, kwargs):
    seen: dict[str, Any] = {}

    def fake(*a: Any, **k: Any) -> dict[str, Any]:
        seen["args"], seen["kwargs"] = a, k
        return {"ok": True, "bridge": bridge}

    monkeypatch.setattr(importlib.import_module(f"refinery.ops.{module}"), func, fake)
    out = getattr(_platform, bridge)(*args, **kwargs)
    assert out == {"ok": True, "bridge": bridge}
    assert seen["args"] == args
    assert seen["kwargs"] == kwargs


def test_get_secret_bridge(monkeypatch):
    from refinery.ops import secrets

    monkeypatch.setattr(secrets, "get_secret", lambda ctx, name: f"value-of-{name}")
    assert _platform.get_secret(CTX, "gemini_api_key") == "value-of-gemini_api_key"
