from __future__ import annotations

from datetime import UTC, datetime

import pytest

from refinery.aws import sagemaker as sm
from refinery.handlers import reaper
from tests.aws.labeling_helpers import StubSession, set_env

ARN = "arn:aws:sagemaker:us-west-2:123456789012:training-job/"
T = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)
    monkeypatch.setenv("REFINERY_STAGE", "poc")
    monkeypatch.setattr(sm.time, "time", lambda: 1_000_000.0)


def _summ(name):
    return {
        "TrainingJobName": name,
        "TrainingJobArn": ARN + name,
        "CreationTime": T,
        "TrainingJobStatus": "InProgress",
    }


def _script(s, overdue: bool):
    st = s.stubbers["sagemaker"]
    st.add_response(
        "list_training_jobs",
        {"TrainingJobSummaries": [_summ("refinery-poc-a"), _summ("refinery-poc-b")]},
        {"StatusEquals": "InProgress", "NameContains": "refinery-poc-"},
    )
    st.add_response(
        "list_tags",
        {"Tags": [{"Key": "refinery:deadline", "Value": "500"}]},
        {"ResourceArn": ARN + "refinery-poc-a"},
    )
    st.add_response(
        "list_tags",
        {"Tags": [{"Key": "refinery:deadline", "Value": "9999999"}]},
        {"ResourceArn": ARN + "refinery-poc-b"},
    )
    st.add_response("stop_training_job", {}, {"TrainingJobName": "refinery-poc-a"})


def test_stops_only_overdue_and_notifies(monkeypatch):
    monkeypatch.setenv("REFINERY_SNS_URGENT_ARN", "arn:aws:sns:us-west-2:123456789012:urgent")
    s = StubSession(("sagemaker", "sns"))
    _script(s, True)
    s.stubbers["sns"].add_response("publish", {"MessageId": "1"}, None)
    assert reaper.handler({}, None, session=s) == {"stopped": ["refinery-poc-a"]}
    s.stubbers["sagemaker"].assert_no_pending_responses()
    s.stubbers["sns"].assert_no_pending_responses()


def test_no_sns_when_unset_or_nothing_overdue(monkeypatch):
    monkeypatch.delenv("REFINERY_SNS_URGENT_ARN", raising=False)
    s = StubSession(("sagemaker",))
    _script(s, True)
    assert reaper.handler({}, None, session=s)["stopped"] == ["refinery-poc-a"]
    s2 = StubSession(("sagemaker",))
    s2.stubbers["sagemaker"].add_response("list_training_jobs", {"TrainingJobSummaries": []})
    assert reaper.handler({}, None, session=s2) == {"stopped": []}
