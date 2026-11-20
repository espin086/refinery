from __future__ import annotations

import io
import json
import tarfile

import pytest

from refinery.aws import sagemaker as sm
from refinery.ops import models as ops_models
from refinery.ops import training as ops
from refinery.training import train
from tests.aws.labeling_helpers import StubSession
from tests.ml.conftest import COMMIT, safetensors_bytes

JOB_ARN = "arn:aws:sagemaker:us-west-2:123456789012:training-job/j"


def make_base(d, extra=None):
    (d / "model.safetensors").write_bytes(safetensors_bytes())
    (d / "config.json").write_text("{}")
    files = [
        {"path": p, "sha256": train._sha256(d / p)} for p in ("model.safetensors", "config.json")
    ]
    (d / "provenance.json").write_text(
        json.dumps({"files": files, "repo": "r", "revision": COMMIT})
    )
    for name, body in (extra or {}).items():
        (d / name).write_bytes(body)


def test_train_loader_guard_accepts_verified_copy(tmp_path):
    make_base(tmp_path)
    assert train.verify_base_dir(tmp_path)["revision"] == COMMIT


def test_train_loader_guard_refuses_bin_file(tmp_path):
    make_base(tmp_path, {"pytorch_model.bin": b"pickle"})
    with pytest.raises(train.BaseModelError, match="non-safetensors"):
        train.verify_base_dir(tmp_path)


def test_train_loader_guard_refuses_tamper_missing_provenance_and_remote_code(tmp_path):
    with pytest.raises(train.BaseModelError, match="provenance"):
        train.verify_base_dir(tmp_path)
    make_base(tmp_path)
    (tmp_path / "model.safetensors").write_bytes(safetensors_bytes() + b"x")
    with pytest.raises(train.BaseModelError, match="SHA-256"):
        train.verify_base_dir(tmp_path)
    d2 = tmp_path / "two"
    d2.mkdir()
    make_base(d2, {"modeling.py": b"import os"})
    with pytest.raises(train.BaseModelError):
        train.verify_base_dir(d2)


def test_lora_rank_bounds():
    assert train.parse_args(["--lora_r", "64"]).lora_r == 64
    for bad in ("3", "65"):
        with pytest.raises(SystemExit):
            train.parse_args(["--lora_r", bad])


def test_sagemaker_request_has_base_channel_and_spot():
    session = StubSession(("sagemaker",))
    cap = {}
    session.clients["sagemaker"].meta.events.register(
        "before-parameter-build.sagemaker.CreateTrainingJob", lambda params, **_: cap.update(params)
    )
    session.stubbers["sagemaker"].add_response("create_training_job", {"TrainingJobArn": JOB_ARN})
    sm.start_training(
        session,
        trn_id="trn_X",
        job_name="j",
        image_uri="img",
        role_arn="arn:aws:iam::1:role/r",
        instance_type="ml.g5.2xlarge",
        spot=True,
        max_hours=2,
        train_s3_uri="s3://d/train/",
        eval_s3_uri="s3://d/eval/",
        base_s3_uri="s3://a/base-models/r/c/",
        output_s3_uri="s3://a/o",
        checkpoint_s3_uri="s3://a/ck",
        source_s3_uri="s3://a/src.tar.gz",
        hyperparameters={},
        tags={},
    )
    chans = {
        c["ChannelName"]: c["DataSource"]["S3DataSource"]["S3Uri"] for c in cap["InputDataConfig"]
    }
    assert chans["base"] == "s3://a/base-models/r/c/"
    assert set(chans) == {"train", "eval", "base"}
    assert cap["EnableManagedSpotTraining"] is True
    assert cap["CheckpointConfig"] == {"S3Uri": "s3://a/ck"}
    assert any(t["Key"] == "refinery:deadline" for t in cap["Tags"])


def test_fireworks_backend_is_refused_with_reason():
    with pytest.raises(ops.TrainingError, match="Fine-tuning: Not Supported"):
        ops.check_backend("fireworks", "google/gemma-4-E4B-it")


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, name, ret=None):
        def f(*a, **k):
            self.calls.append((name, a, k))
            return ret if ret is not None else {}

        return f


@pytest.fixture
def wired(ctx, monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(ctx, "reload", lambda: None)  # settings come from the fixture
    s3 = ctx.session.client("s3")
    s3.put_object(
        Bucket=ctx.settings.bucket("datasets"),
        Key="support-tickets/2026.12.1/manifest.json",
        Body=b"{}",
    )
    monkeypatch.setattr(ops_models, "get_provenance", lambda *a, **k: {"files": []})
    for n in ("infra_up", "infra_down", "datasets_export"):
        monkeypatch.setattr(ops._platform, n, rec(n))
    monkeypatch.setattr(ops, "put_item", rec("put_item"))
    monkeypatch.setattr(ops.sm, "start_training", rec("start", "arn"))
    monkeypatch.setattr(ops.sm, "package_source", lambda d: b"tar")
    monkeypatch.setattr(ops.sm, "stop", rec("stop"))
    monkeypatch.setattr(
        ops.security,
        "load_models",
        lambda: {
            "default": "google/gemma-4-E4B-it",
            "models": {},
            "fireworks_trainable": [],
        },
    )
    monkeypatch.setattr(
        ops.security,
        "check_repo",
        lambda repo: {"revision": COMMIT, "license": "Apache-2.0", "publisher": "google"},
    )
    return rec


def _job(status):
    return {
        "status": status,
        "billable_seconds": 100,
        "training_seconds": 300,
        "failure_reason": "x",
    }


def test_run_ephemeral_spot_and_always_down(ctx, wired, monkeypatch):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, body in (
            ("adapter_model.safetensors", safetensors_bytes()),
            ("adapter_config.json", b'{"r":16}'),
            ("evaluation.json", json.dumps({"base_accuracy": 0.2, "tuned_accuracy": 0.9}).encode()),
            ("model_card.md", b"card"),
        ):
            ti = tarfile.TarInfo(name)
            ti.size = len(body)
            tar.addfile(ti, io.BytesIO(body))
    monkeypatch.setattr(ops.sm, "describe", lambda s, j: _job("Completed"))
    ctx.session.client("s3").put_object(
        Bucket=ctx.settings.bucket("artifacts"),
        Key="runs/PLACEHOLDER",
        Body=b"",
    )
    real_finalize = ops.finalize_outputs

    def finalize(c, trn, job, uri, s3=None):
        c.session.client("s3").put_object(
            Bucket=c.settings.bucket("artifacts"),
            Key=f"runs/{trn}/output/{job}/output/model.tar.gz",
            Body=out.getvalue(),
        )
        return real_finalize(c, trn, job, uri, s3=s3)

    monkeypatch.setattr(ops, "finalize_outputs", finalize)
    r = ops.run(ctx, "support-tickets@2026.12.1", ephemeral=True, wait=True, poll_s=0)
    assert r["evaluation"]["tuned_accuracy"] == 0.9
    names = [c[0] for c in wired.calls]
    assert names.index("infra_up") < names.index("start") < names.index("infra_down")
    start_kw = next(c for c in wired.calls if c[0] == "start")[2]
    assert start_kw["spot"] is True and start_kw["base_s3_uri"].endswith(f"/{COMMIT}/")
    stored = ctx.session.client("s3").list_objects_v2(
        Bucket=ctx.settings.bucket("artifacts"), Prefix=f"runs/{r['trn_id']}/"
    )
    keys = {o["Key"].split(f"{r['trn_id']}/")[1] for o in stored["Contents"]}
    assert {
        "adapter/adapter_model.safetensors",
        "adapter/adapter_config.json",
        "evaluation.json",
        "model_card.md",
    } <= keys


def test_run_failed_job_still_takes_component_down(ctx, wired, monkeypatch):
    monkeypatch.setattr(ops.sm, "describe", lambda s, j: _job("Failed"))
    with pytest.raises(ops.TrainingError, match="Failed"):
        ops.run(ctx, "support-tickets@2026.12.1", ephemeral=True, wait=True, poll_s=0)
    assert [c[0] for c in wired.calls].count("infra_down") == 1


def test_run_error_before_job_still_takes_component_down(ctx, wired, monkeypatch):
    monkeypatch.setattr(ops._platform, "datasets_export", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        ops.run(ctx, "support-tickets@2026.12.1", ephemeral=True, wait=True)
    assert [c[0] for c in wired.calls].count("infra_down") == 1


def test_run_preconditions(ctx, wired, monkeypatch):
    with pytest.raises(ops.TrainingError, match="needs --wait"):
        ops.run(ctx, "support-tickets@2026.12.1", ephemeral=True, wait=False)
    with pytest.raises(ops.TrainingError, match="not published"):
        ops.run(ctx, "support-tickets@2026.12.9", ephemeral=False)
    monkeypatch.setattr(ops_models, "get_provenance", lambda *a, **k: None)
    with pytest.raises(ops.TrainingError, match="not imported"):
        ops.run(ctx, "support-tickets@2026.12.1", ephemeral=False)
    monkeypatch.setattr(ops.security, "check_repo", lambda r: {"revision": ""})
    with pytest.raises(Exception, match="40-character"):
        ops.run(ctx, "support-tickets@2026.12.1", ephemeral=False)
