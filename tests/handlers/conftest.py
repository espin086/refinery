import pytest
from moto import mock_aws

from refinery.aws import tenant
from refinery.aws.control import Control
from tests.aws import helpers


@pytest.fixture
def env(monkeypatch):
    helpers.fake_env(monkeypatch)
    tenant.clear_cache()
    with mock_aws():
        settings = helpers.make_settings()
        helpers.create_infra(settings)
        yield settings


@pytest.fixture
def control(env):
    return Control(env)
