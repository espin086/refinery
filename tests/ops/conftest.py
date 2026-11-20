import pytest
from moto import mock_aws

from refinery.aws import tenant
from refinery.aws.control import Control
from refinery.ops import terraform
from tests.aws import helpers as h
from tests.ops import helpers as oh


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Settings over moto with the CLI's config directory pointed at tmp_path."""
    h.fake_env(monkeypatch)
    monkeypatch.setenv("REFINERY_CONFIG_DIR", str(tmp_path))
    tenant.clear_cache()
    with mock_aws():
        settings = h.make_settings()
        h.create_infra(settings)
        yield settings


@pytest.fixture
def control(env):
    return Control(env)


@pytest.fixture
def ctx(env, tmp_path):
    return oh.make_ctx(tmp_path, env, assume_yes=False)


@pytest.fixture
def fake_tf(env, monkeypatch, tmp_path):
    """Replace every terraform/aws subprocess; the Lambda zip build is stubbed too."""
    fake = oh.FakeTerraform(env)
    monkeypatch.setattr(terraform, "_exec", fake)
    zip_path = tmp_path / "lambda.zip"
    zip_path.write_bytes(b"zip")
    monkeypatch.setattr(terraform, "build_lambda_zip", lambda: zip_path)
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    # moto has no SageMaker job listings; tests that care patch these themselves
    monkeypatch.setattr("refinery.ops.infra._running_sagemaker", lambda ctx, kind: [])
    return fake
