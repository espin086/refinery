from __future__ import annotations

import json

import boto3
import pytest
from moto import mock_aws

from refinery.dataset_types import _common
from refinery.dataset_types.registry import PII_OPTION
from refinery.handlers import gt_post, gt_pre
from tests.aws.labeling_helpers import REGION, set_env


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)


def test_pre_shapes_task_input():
    ev = {
        "version": "2018-10-16",
        "labelingJobArn": "x",
        "dataObject": {"source": "text", "record_id": "r1"},
    }
    assert gt_pre.handler(ev) == {
        "taskInput": {"taskObject": "text", "recordId": "r1"},
        "isHumanAnnotationRequired": "true",
    }


def _ann(worker, label):
    return {
        "workerId": worker,
        "annotationData": {"content": json.dumps({"category": {"label": label}})},
    }


def test_parse_answer_matches_template_field():
    # the template's crowd-classifier name is the key the worker answer is stored under
    assert f'name="{gt_post.ANSWER_FIELD}"' in _common.gt_template("h", ("a", "b"))
    assert gt_post.parse_answer(json.dumps({"category": {"label": "x"}})) == "x"
    assert gt_post.parse_answer("not json") is None
    assert gt_post.parse_answer("{}") is None


def test_majority_and_ties():
    assert gt_post.majority(["b", "a", "b"]) == "b"
    assert (
        gt_post.majority(["b", "a"]) == "a"
    )  # tie -> lexical; core.consolidate re-breaks with the model
    assert gt_post.majority([]) is None


@mock_aws
def test_post_reads_payload_and_keeps_every_answer():
    s3 = boto3.client("s3", region_name=REGION)
    s3.create_bucket(Bucket="gt-bucket", CreateBucketConfiguration={"LocationConstraint": REGION})
    items = [
        {
            "datasetObjectId": "0",
            "dataObject": {"source": "t"},
            "annotations": [_ann("w1", "billing"), _ann("w2", "billing"), _ann("w3", "other")],
        },
        {
            "datasetObjectId": "1",
            "dataObject": {"source": "t"},
            "annotations": [_ann("w1", "a"), _ann("w2", "b")],
        },
        {
            "datasetObjectId": "2",
            "dataObject": {"source": "t"},
            "annotations": [
                _ann("w1", PII_OPTION),
                {"workerId": "w2", "annotationData": {"content": "garbage"}},
            ],
        },
    ]
    s3.put_object(Bucket="gt-bucket", Key="p/payload.json", Body=json.dumps(items).encode())
    ev = {
        "version": "2018-10-16",
        "labelingJobArn": "x",
        "labelAttributeName": "issue-category",
        "payload": {"s3Uri": "s3://gt-bucket/p/payload.json"},
    }
    out = gt_post.handler(ev)
    c = [o["consolidatedAnnotation"]["content"]["issue-category"] for o in out]
    assert [o["datasetObjectId"] for o in out] == ["0", "1", "2"]
    assert c[0]["label"] == "billing"
    assert c[0]["answers"] == [
        {"workerId": "w1", "label": "billing"},
        {"workerId": "w2", "label": "billing"},
        {"workerId": "w3", "label": "other"},
    ]
    assert c[1]["label"] == "a"  # tie
    assert len(c[1]["answers"]) == 2
    assert c[2]["label"] == PII_OPTION and len(c[2]["answers"]) == 1  # unreadable answer skipped
