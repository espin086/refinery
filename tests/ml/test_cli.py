from __future__ import annotations

import importlib

import pytest
from typer.testing import CliRunner

APPS = ["model", "train", "fireworks", "eval", "report", "poc"]


@pytest.mark.parametrize("name", APPS)
def test_each_group_exposes_typer_app_with_help(name):
    app = importlib.import_module(f"refinery.cli.{name}").app
    r = CliRunner().invoke(app, ["--help"])
    assert r.exit_code == 0 and "Usage" in r.output


def test_fireworks_help_describes_vllm_as_default():
    from refinery.cli.fireworks import app

    out = CliRunner().invoke(app, ["deploy", "--help"]).output
    assert "vllm" in out and "default" in out
    assert "vLLM container" in CliRunner().invoke(app, ["--help"]).output


def test_train_help_lists_contract_options():
    from refinery.cli.train import app

    out = CliRunner().invoke(app, ["run", "--help"]).output
    for opt in (
        "--dataset",
        "--base",
        "--revision",
        "--instance",
        "--on-demand",
        "--max-hours",
        "--wait",
        "--ephemeral",
        "--backend",
    ):
        assert opt in out
