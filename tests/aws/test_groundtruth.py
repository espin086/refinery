from __future__ import annotations

import json
from datetime import UTC, datetime

import boto3
import pytest
from moto import mock_aws

from refinery.aws import groundtruth as gt
from refinery.core.consolidate import PII_FLAG_VALUE
from refinery.dataset_types.registry import PII_OPTION
from tests.aws.labeling_helpers import REGION, StubSession, set_env


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)


KW = dict(
    job_name="rf-poc-job-1",
    manifest_s3_uri="s3://b/m.jsonl",
    output_s3_uri="s3://b/out",
    template_s3_uri="s3://b/t.html",
    role_arn="arn:aws:iam::123456789012:role/r",
    workteam_arn="arn:aws:sagemaker:us-west-2:123456789012:workteam/private-crowd/w",
    pre_lambda_arn="arn:aws:lambda:us-west-2:123456789012:function:pre",
    post_lambda_arn="arn:aws:lambda:us-west-2:123456789012:function:post",
    title="t",
    description="d",
    workers_per_item=3,
)
ARN = "arn:aws:sagemaker:us-west-2:123456789012:labeling-job/rf-poc-job-1"


def _expected(tier_extra: dict, input_extra: dict) -> dict:
    task = {
        "WorkteamArn": KW["workteam_arn"],
        "UiConfig": {"UiTemplateS3Uri": "s3://b/t.html"},
        "PreHumanTaskLambdaArn": KW["pre_lambda_arn"],
        "TaskTitle": "t",
        "TaskDescription": "d",
        "NumberOfHumanWorkersPerDataObject": 3,
        "TaskTimeLimitInSeconds": 600,
        "TaskAvailabilityLifetimeInSeconds": 864000,
        "MaxConcurrentTaskCount": 1000,
        "AnnotationConsolidationConfig": {
            "AnnotationConsolidationLambdaArn": KW["post_lambda_arn"]
        },
        **tier_extra,
    }
    return {
        "LabelingJobName": "rf-poc-job-1",
        "LabelAttributeName": "issue-category",
        "InputConfig": {
            "DataSource": {"S3DataSource": {"ManifestS3Uri": "s3://b/m.jsonl"}},
            **input_extra,
        },
        "OutputConfig": {"S3OutputPath": "s3://b/out"},
        "RoleArn": KW["role_arn"],
        "HumanTaskConfig": task,
    }


def test_manifest_lines():
    body = gt.build_manifest(
        [{"record_id": "r1", "source": "héllo", "x": 1}, {"record_id": "r2", "source": "b"}]
    )
    rows = [json.loads(line) for line in body.decode().splitlines()]
    assert rows == [{"source": "héllo", "record_id": "r1"}, {"source": "b", "record_id": "r2"}]
    assert gt.build_manifest([]) == b""


@pytest.mark.parametrize(
    ("price", "parts"),
    [
        (0.036, (0, 3, 6)),
        ("0.012", (0, 1, 2)),
        (1.5, (1, 50, 0)),
        (0.08, (0, 8, 0)),
    ],
)
def test_price_parts(price, parts):
    p = gt.price_parts(price)
    assert (p["Dollars"], p["Cents"], p["TenthFractionsOfACent"]) == parts


def test_private_tier_never_sets_price_or_classifiers():
    s = StubSession(("sagemaker",))
    s.stubbers["sagemaker"].add_response(
        "create_labeling_job", {"LabelingJobArn": ARN}, _expected({}, {})
    )
    # a price passed with the private tier is ignored
    assert gt.create_job(s, tier="private", price_usd=0.05, **KW) == ARN
    s.stubbers["sagemaker"].assert_no_pending_responses()


def test_public_tier_sets_price_and_classifiers():
    s = StubSession(("sagemaker",))
    exp = _expected(
        {
            "PublicWorkforceTaskPrice": {
                "AmountInUsd": {"Dollars": 0, "Cents": 3, "TenthFractionsOfACent": 6}
            }
        },
        {
            "DataAttributes": {
                "ContentClassifiers": [
                    "FreeOfPersonallyIdentifiableInformation",
                    "FreeOfAdultContent",
                ]
            }
        },
    )
    s.stubbers["sagemaker"].add_response("create_labeling_job", {"LabelingJobArn": ARN}, exp)
    assert gt.create_job(s, tier="public", price_usd=0.036, **KW) == ARN
    s.stubbers["sagemaker"].assert_no_pending_responses()


def test_public_without_price_refused():
    s = StubSession(("sagemaker",))
    with pytest.raises(ValueError, match="price"):
        gt.create_job(s, tier="public", **KW)


def test_describe():
    s = StubSession(("sagemaker",))
    s.stubbers["sagemaker"].add_response(
        "describe_labeling_job",
        {
            "LabelingJobStatus": "InProgress",
            "LabelCounters": {"TotalLabeled": 4, "HumanLabeled": 4},
            "CreationTime": datetime(2026, 11, 20, tzinfo=UTC),
            "LastModifiedTime": datetime(2026, 11, 20, tzinfo=UTC),
            "JobReferenceCode": "x",
            "LabelingJobName": "rf-poc-job-1",
            "LabelingJobArn": ARN,
            "InputConfig": {"DataSource": {"S3DataSource": {"ManifestS3Uri": "s3://b/m"}}},
            "OutputConfig": {"S3OutputPath": "s3://b/out"},
            "RoleArn": KW["role_arn"],
            "HumanTaskConfig": _expected({}, {})["HumanTaskConfig"],
        },
        {"LabelingJobName": "rf-poc-job-1"},
    )
    d = gt.describe(s, "rf-poc-job-1")
    assert d["status"] == "InProgress"
    assert d["counters"]["HumanLabeled"] == 4


@mock_aws
def test_read_output_one_judgment_per_worker_answer():
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket="bkt-test", CreateBucketConfiguration={"LocationConstraint": REGION})
    lines = [
        {
            "source": "t1",
            "record_id": "r1",
            "issue-category": {
                "label": "billing",
                "answers": [
                    {"workerId": "w1", "label": "billing"},
                    {"workerId": "w2", "label": "billing"},
                    {"workerId": "w3", "label": "other"},
                ],
            },
            "issue-category-metadata": {"type": "groundtruth/custom"},
        },
        {
            "source": "t2",
            "record_id": "r2",
            "issue-category": {
                "label": PII_OPTION,
                "answers": [{"workerId": "w1", "label": PII_OPTION}],
            },
        },
    ]
    s3.put_object(
        Bucket="bkt-test",
        Key="out/rf-poc-job-1/manifests/output/output.manifest",
        Body="\n".join(json.dumps(x) for x in lines).encode(),
    )
    js = gt.read_output(
        boto3.Session(region_name=REGION),
        "s3://bkt-test/out",
        "rf-poc-job-1",
        "issue-category",
        "public",
        "job_X",
    )
    assert len(js) == 4
    assert {j.record_id for j in js} == {"r1", "r2"}
    assert all(j.source == "human" and j.tier == "public" and j.job_id == "job_X" for j in js)
    assert [j.value for j in js if j.record_id == "r1"] == ["billing", "billing", "other"]
    assert [j.value for j in js if j.record_id == "r2"] == [PII_FLAG_VALUE]
    ann = {j.annotator for j in js}
    assert all(a and len(a) == 12 and a != "w1" for a in ann)
    assert len(ann) == 3  # w1, w2, w3 hashed distinctly; w1 repeats across records
