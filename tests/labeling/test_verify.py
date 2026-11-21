from __future__ import annotations

import json
from datetime import UTC, date, datetime

import boto3
import pytest

from refinery.config import Settings
from refinery.core.keys import Zone
from refinery.core.models import Grant, Judgment, Record
from refinery.core.sourcing import NotAllowed
from refinery.dataset_types import registry
from refinery.labeling import verify
from tests.aws.labeling_helpers import REGION, StubSession, set_env

SID = "sup_" + "0" * 26
RID = "run_" + "1" * 26
PLUGIN = registry.get("support-tickets")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    set_env(monkeypatch)


def _grant(tiers=("private",)) -> Grant:
    return Grant(
        grant_id="grt_" + "2" * 26,
        supplier_id=SID,
        uses=["training"],
        starts=date(2026, 1, 1),
        agreement_sha256="0" * 64,
        labeling_tiers=list(tiers),
    )


def _rec(i: int, text: str) -> Record:
    return Record(
        record_id=f"r{i:03d}",
        dataset_type="support-tickets",
        supplier_id=SID,
        run_id=RID,
        source="upload",
        source_ref=str(i),
        content={"messages": [{"role": "customer", "text": text}]},
    )


def _pre(rid: str, conf: float) -> Judgment:
    return Judgment(
        record_id=rid,
        task=PLUGIN.task,
        value="order",
        source="model",
        tier="model",
        confidence=conf,
        job_id="pre",
        at=datetime.now(UTC),
    )


RECS = [_rec(i, f"My order number is wrong, please help {i}") for i in range(10)]
PRE = [_pre(f"r{i:03d}", 0.5 if i < 3 else 0.95) for i in range(10)]


def test_low_confidence_first_then_stable_audit():
    a = verify.build_verification_set(
        RECS, PRE, _grant(), PLUGIN, workforce="private", records=5, seed=7
    )
    b = verify.build_verification_set(
        RECS, PRE, _grant(), PLUGIN, workforce="private", records=5, seed=7
    )
    assert a == b
    ids = [i["record_id"] for i in a["items"]]
    assert set(ids[:3]) == {"r000", "r001", "r002"}
    assert len(ids) == 5 and a["tier"] == "private"
    assert "3 below confidence" in a["reason"]
    assert "My order number" in a["items"][0]["source"]
    c = verify.build_verification_set(
        RECS, PRE, _grant(), PLUGIN, workforce="private", records=5, seed=8
    )
    assert [i["record_id"] for i in c["items"]][:3] == ids[:3]


def test_default_size_is_low_plus_audit_fraction():
    r = verify.build_verification_set(
        RECS, PRE, _grant(), PLUGIN, workforce="private", audit_fraction=0.2
    )
    assert len(r["items"]) == 3 + 2


def test_public_refused_when_grant_lacks_it():
    with pytest.raises(NotAllowed):
        verify.build_verification_set(
            RECS, PRE, _grant(("private",)), PLUGIN, workforce="public", records=5
        )


def test_public_uses_excerpts_and_drops_identifiers():
    recs = [
        _rec(0, "Please call me at 415-555-0100 about my order"),
        _rec(1, "My order is late"),
        _rec(2, "Wrong item received"),
    ]
    pre = [_pre(r.record_id, 0.1) for r in recs]
    r = verify.build_verification_set(
        recs, pre, _grant(("public",)), PLUGIN, workforce="public", records=2
    )
    assert r["tier"] == "public"
    ids = [i["record_id"] for i in r["items"]]
    assert ids == ["r001", "r002"]  # r000 dropped, the next candidate fills the slot
    assert "dropped for identifiers" in r["reason"]


def test_auto_never_picks_public_full_records():
    r = verify.build_verification_set(RECS, PRE, _grant(("private", "public")), PLUGIN, records=3)
    assert r["tier"] == "private"


def _settings(extra=None) -> Settings:
    base = {
        "private_workteam_arn": "arn:aws:sagemaker:us-west-2:123456789012:workteam/private-crowd/w",
        "labeling_role_arn": "arn:aws:iam::123456789012:role/gt",
        "gt_pre_lambda_arn": "arn:aws:lambda:us-west-2:123456789012:function:pre",
        "gt_post_lambda_arn": "arn:aws:lambda:us-west-2:123456789012:function:post",
    }
    return Settings(
        stage="poc",
        account_id="123456789012",
        region=REGION,
        table="t",
        buckets={z.value: f"rf-{z.value}" for z in Zone},
        extra={**base, **(extra or {})},
    )


def test_start_verification_writes_files_and_creates_job():
    from moto import mock_aws

    with mock_aws():
        real = boto3.Session(region_name=REGION)
        real.client("s3").create_bucket(
            Bucket="rf-labeled", CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        s = StubSession(("sagemaker",), real=real)
        cap = {}
        s.clients["sagemaker"].meta.events.register(
            "before-parameter-build.sagemaker.CreateLabelingJob",
            lambda params, **_: cap.update(params),
        )
        s.stubbers["sagemaker"].add_response(
            "create_labeling_job",
            {"LabelingJobArn": "arn:aws:sagemaker:us-west-2:123456789012:labeling-job/x"},
        )
        job = verify.start_verification(
            s,
            _settings(),
            SID,
            RID,
            plugin=PLUGIN,
            clean_records=RECS,
            prelabels=PRE,
            grant=_grant(),
            workforce="private",
            records=4,
        )
        assert job["tier"] == "private" and job["records"] == 4 and job["status"] == "InProgress"
        assert job["job_id"].startswith("job_") and job["task"] == "issue-category"
        assert "_" not in cap["LabelingJobName"] and len(cap["LabelingJobName"]) <= 63
        h = cap["HumanTaskConfig"]
        assert "PublicWorkforceTaskPrice" not in h and h["NumberOfHumanWorkersPerDataObject"] == 1
        assert "DataAttributes" not in cap["InputConfig"]
        base = f"{SID}/{RID}/gt/{job['job_id']}"
        assert (
            cap["InputConfig"]["DataSource"]["S3DataSource"]["ManifestS3Uri"]
            == f"s3://rf-labeled/{base}/manifest.jsonl"
        )
        assert job["s3_output"] == f"s3://rf-labeled/{base}/output"
        s3 = real.client("s3")
        man = (
            s3.get_object(Bucket="rf-labeled", Key=f"{base}/manifest.jsonl")["Body"].read().decode()
        )
        assert len(man.splitlines()) == 4 and json.loads(man.splitlines()[0])["record_id"] == "r000"
        tpl = (
            s3.get_object(Bucket="rf-labeled", Key=f"{base}/template.liquid.html")["Body"]
            .read()
            .decode()
        )
        assert 'name="category"' in tpl and "task.input.taskObject" in tpl


def test_start_verification_public_needs_price_and_arn_fallback():
    from moto import mock_aws

    with mock_aws():
        real = boto3.Session(region_name=REGION)
        real.client("s3").create_bucket(
            Bucket="rf-labeled", CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        s = StubSession(("sagemaker",), real=real)
        kw = dict(
            plugin=PLUGIN,
            clean_records=RECS,
            prelabels=PRE,
            grant=_grant(("public",)),
            workforce="public",
            records=2,
        )
        with pytest.raises(ValueError, match="price"):
            verify.start_verification(s, _settings(), SID, RID, **kw)
        cap = {}
        s.clients["sagemaker"].meta.events.register(
            "before-parameter-build.sagemaker.CreateLabelingJob",
            lambda params, **_: cap.update(params),
        )
        s.stubbers["sagemaker"].add_response(
            "create_labeling_job",
            {"LabelingJobArn": "arn:aws:sagemaker:us-west-2:123456789012:labeling-job/x"},
        )
        job = verify.start_verification(s, _settings(), SID, RID, price_usd=0.036, **kw)
        h = cap["HumanTaskConfig"]
        assert h["WorkteamArn"].endswith(":workteam/public-crowd/default")
        assert h["NumberOfHumanWorkersPerDataObject"] == 3
        assert cap["InputConfig"]["DataAttributes"]["ContentClassifiers"]
        assert job["tier"] == "public"
