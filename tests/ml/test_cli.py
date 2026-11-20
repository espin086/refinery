from __future__ import annotations

import re

import importlib

import pytest
from typer.testing import CliRunner

APPS = ["model", "train", "fireworks", "eval", "report", "poc"]


@pytest.mark.parametrize("name", APPS)
def test_each_group_exposes_typer_app_with_help(name):
    app = importlib.import_module(f"refinery.cli.{name}").app
    r = CliRunner().invoke(app, ["--help"])
    assert r.exit_code == 0 and "Usage" in r.output


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# CI sets FORCE_COLOR=1, which makes Rich split option names with color codes.
_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200", "FORCE_COLOR": ""}


def _plain(text: str) -> str:
    return " ".join(_ANSI.sub("", text).split())


def test_fireworks_help_describes_vllm_as_default():
    from refinery.cli.fireworks import app

    out = _plain(CliRunner().invoke(app, ["deploy", "--help"], env=_ENV).output)
    assert "vllm" in out and "default" in out
    assert "vLLM container" in _plain(CliRunner().invoke(app, ["--help"], env=_ENV).output)


def test_train_help_lists_contract_options():
    from refinery.cli.train import app

    out = _plain(CliRunner().invoke(app, ["run", "--help"], env=_ENV).output)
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
