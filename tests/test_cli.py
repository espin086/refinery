"""CLI wiring tests."""

from __future__ import annotations

from typer.testing import CliRunner

from refinery import __version__
from refinery.cli.main import app

runner = CliRunner()


def test_version_flag() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout
