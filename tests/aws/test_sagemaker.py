from __future__ import annotations

import io
import json
import tarfile
from datetime import UTC, datetime
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from refinery.aws import sagemaker as sm
from tests.aws.labeling_helpers import REGION, StubSession, set_env

TRAINING = Path(__file__).resolve().parents[2] / "src" / "refinery" / "training"
JOB_ARN = "arn:aws:sagemaker:us-west-2:123456789012:training-job/refinery-poc-trn1"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)
    monkeypatch.setattr(sm.time, "time", lambda: 1_000_000.0)


def _start(session, spot: bool, eval_uri=None):
    return sm.start_training(
        session,
        trn_id="trn_X",
        job_name="refinery-poc-trn1",
        image_uri="763104351884.dkr.ecr.us-west-2.amazonaws.com/huggingface-pytorch-training:x",
        role_arn="arn:aws:iam::123456789012:role/r",
        instance_type="ml.g5.2xlarge",
        spot=spot,
        max_hours=4,
        train_s3_uri="s3://d/train/",
        eval_s3_uri=eval_uri,
        output_s3_uri="s3://a/runs/trn_X/output",
        checkpoint_s3_uri="s3://a/runs/trn_X/ckpt",
        source_s3_uri="s3://a/runs/trn_X/source/sourcedir.tar.gz",
        hyperparameters={"epochs": 3, "base_model": "google/gemma", "categories": "a,b"},
        tags={"refinery:supplier": "pool"},
    )


def _capture(session, spot, **kw):
    cap = {}
    c = session.clients["sagemaker"]
    c.meta.events.register(
        "before-parameter-build.sagemaker.CreateTrainingJob", lambda params, **_: cap.update(params)
    )
    session.stubbers["sagemaker"].add_response("create_training_job", {"TrainingJobArn": JOB_ARN})
    assert _start(session, spot, **kw) == JOB_ARN
    return cap


def test_spot_settings_hyperparameters_and_deadline_tag():
    p = _capture(StubSession(("sagemaker",)), True, eval_uri="s3://d/eval/")
    assert p["EnableManagedSpotTraining"] is True
    assert p["StoppingCondition"] == {"MaxRuntimeInSeconds": 14400, "MaxWaitTimeInSeconds": 18000}
    assert (
        p["StoppingCondition"]["MaxWaitTimeInSeconds"]
        >= p["StoppingCondition"]["MaxRuntimeInSeconds"]
    )
    assert p["CheckpointConfig"] == {"S3Uri": "s3://a/runs/trn_X/ckpt"}
    assert p["EnableNetworkIsolation"] is False
    hp = p["HyperParameters"]
    assert hp["sagemaker_program"] == '"train.py"'
    assert hp["sagemaker_submit_directory"] == '"s3://a/runs/trn_X/source/sourcedir.tar.gz"'
    assert hp["epochs"] == "3"
    assert hp["base_model"] == '"google/gemma"'
    assert all(isinstance(v, str) for v in hp.values())
    tags = {t["Key"]: t["Value"] for t in p["Tags"]}
    assert tags["refinery:deadline"] == str(1_000_000 + 4 * 3600 + 1800)
    assert tags["refinery:supplier"] == "pool"
    assert [c["ChannelName"] for c in p["InputDataConfig"]] == ["train", "eval"]
    assert p["ResourceConfig"]["InstanceType"] == "ml.g5.2xlarge"


def test_on_demand_has_no_wait_time():
    p = _capture(StubSession(("sagemaker",)), False)
    assert p["EnableManagedSpotTraining"] is False
    assert p["StoppingCondition"] == {"MaxRuntimeInSeconds": 14400}
    assert [c["ChannelName"] for c in p["InputDataConfig"]] == ["train"]


def test_describe_and_stop():
    s = StubSession(("sagemaker",))
    s.stubbers["sagemaker"].add_response(
        "describe_training_job",
        {
            "TrainingJobName": "j",
            "TrainingJobArn": JOB_ARN,
            "ModelArtifacts": {"S3ModelArtifacts": "s3://a/m"},
            "TrainingJobStatus": "InProgress",
            "SecondaryStatus": "Training",
            "AlgorithmSpecification": {"TrainingInputMode": "File"},
            "ResourceConfig": {"InstanceType": "ml.g5.2xlarge", "VolumeSizeInGB": 100},
            "StoppingCondition": {},
            "CreationTime": datetime(2026, 1, 1, tzinfo=UTC),
            "FinalMetricDataList": [{"MetricName": "delta", "Value": 0.2}],
        },
        {"TrainingJobName": "j"},
    )
    d = sm.describe(s, "j")
    assert d["status"] == "InProgress"
    assert d["metrics"] == {"delta": 0.2}
    s.stubbers["sagemaker"].add_response("stop_training_job", {}, {"TrainingJobName": "j"})
    sm.stop(s, "j")
    s.stubbers["sagemaker"].assert_no_pending_responses()


def test_package_source_is_flat_and_stable():
    a, b = sm.package_source(TRAINING), sm.package_source(TRAINING)
    assert a == b
    with tarfile.open(fileobj=io.BytesIO(a), mode="r:gz") as t:
        names = t.getnames()
    assert "train.py" in names and "requirements.txt" in names and "data.py" in names
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)


@mock_aws
def test_read_evaluation_from_model_tar():
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket="art-bucket", CreateBucketConfiguration={"LocationConstraint": REGION})
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        data = json.dumps({"base_accuracy": 0.4, "tuned_accuracy": 0.8}).encode()
        info = tarfile.TarInfo("evaluation.json")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    s3.put_object(
        Bucket="art-bucket", Key="runs/o/refinery-poc-trn1/output/model.tar.gz", Body=buf.getvalue()
    )
    ev = sm.read_evaluation(
        boto3.Session(region_name=REGION), "s3://art-bucket/runs/o", "refinery-poc-trn1"
    )
    assert ev["tuned_accuracy"] == 0.8
    with pytest.raises(Exception):  # noqa: B017 - missing object
        sm.read_evaluation(boto3.Session(region_name=REGION), "s3://art-bucket/runs/o", "nope")


def test_overdue_jobs_only_past_deadline_and_prefix():
    s = StubSession(("sagemaker",))
    st = s.stubbers["sagemaker"]
    t = datetime(2026, 1, 1, tzinfo=UTC)

    def summ(name):
        return {
            "TrainingJobName": name,
            "TrainingJobArn": f"arn:aws:sagemaker:us-west-2:123456789012:training-job/{name}",
            "CreationTime": t,
            "TrainingJobStatus": "InProgress",
        }

    st.add_response(
        "list_training_jobs",
        {
            "TrainingJobSummaries": [
                summ("refinery-poc-old"),
                summ("refinery-poc-new"),
                summ("refinery-poc-notag"),
                summ("other-job"),
            ]
        },
        {"StatusEquals": "InProgress", "NameContains": "refinery-poc-"},
    )
    for name, tags in (
        ("refinery-poc-old", [{"Key": "refinery:deadline", "Value": "999999"}]),
        ("refinery-poc-new", [{"Key": "refinery:deadline", "Value": "2000000"}]),
        ("refinery-poc-notag", []),
    ):
        st.add_response(
            "list_tags",
            {"Tags": tags},
            {"ResourceArn": f"arn:aws:sagemaker:us-west-2:123456789012:training-job/{name}"},
        )
    out = sm.overdue_jobs(s, "refinery-poc-", now=1_000_000.0)
    assert [j["name"] for j in out] == ["refinery-poc-old"]
