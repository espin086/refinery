# ruff: noqa: E501
import json

import boto3
import pytest
from typer.testing import CliRunner

from refinery.cli.main import app
from tests.ops import helpers as oh
from tests.ops.conftest import env, fake_tf  # noqa: F401  (fixtures shared with tests/ops)


@pytest.fixture
def deployed(env, tmp_path):  # noqa: F811
    """The CLI's config directory holds a stage `test` with outputs, as `refinery deploy` leaves it."""
    key = boto3.client("kms", region_name=oh.REGION).create_key()["KeyMetadata"]["Arn"]
    oh.write_outputs(
        tmp_path, env, platform_kms_key_arn=key, link_broker_url="https://broker.example.test"
    )
    (tmp_path / "test.settings.json").write_text(
        json.dumps({"stage": "test", "region": oh.REGION, "account_id": oh.ACCOUNT})
    )
    return env


@pytest.fixture
def run_cli():
    runner = CliRunner()

    def run(*args, input=None):
        return runner.invoke(app, list(args), input=input)

    return run
