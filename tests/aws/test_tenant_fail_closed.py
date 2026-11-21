"""Tenant isolation fails closed inside Lambda when the data role is missing (ADR 0015)."""

from __future__ import annotations

import pytest

from refinery.aws import tenant
from refinery.config import Settings


def test_missing_data_role_refuses_inside_lambda(monkeypatch):
    settings = Settings.from_env({"REFINERY_DATA_ROLE_ARN": ""})
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "refinery-poc-deidentify")
    with pytest.raises(RuntimeError, match="DATA_ROLE_ARN"):
        tenant.session_for(
            "sup_01HF7YAT00000G40R40M30E209", "run_00000000010000000000000000", settings
        )


def test_missing_data_role_allowed_outside_lambda(monkeypatch):
    settings = Settings.from_env({"REFINERY_DATA_ROLE_ARN": ""})
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    s = tenant.session_for(
        "sup_01HF7YAT00000G40R40M30E209", "run_00000000010000000000000000", settings
    )
    assert s is not None
