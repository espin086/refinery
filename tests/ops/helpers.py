# ruff: noqa: E501
"""Test doubles and seed data for the platform ops: a fake terraform, contexts, records."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import boto3

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.config import Settings
from refinery.core import ledger
from refinery.core.keys import Zone, object_key
from refinery.core.models import Judgment, Record
from refinery.ops import terraform
from refinery.ops.context import Context, StageSettings
from tests.aws import helpers as h

ACCOUNT = "123456789012"
REGION = h.REGION
STATE_BUCKET = f"refinery-tfstate-{ACCOUNT}-{REGION}"


def make_ctx(tmp_path: Path, settings: Settings | None, **ss) -> Context:
    """A Context over the current (moto) AWS, with `tmp_path` as ~/.refinery."""
    ss.setdefault("account_id", ACCOUNT)
    ss.setdefault("region", REGION)
    stage = ss.pop("stage", "test")
    flags = {k: ss.pop(k) for k in ("assume_yes", "dry_run") if k in ss}
    sset = StageSettings(stage=stage, **ss)
    return Context(
        stage=stage,
        stage_settings=sset,
        session=boto3.Session(region_name=REGION),
        config_dir=tmp_path,
        _settings=settings,
        **flags,
    )


def write_outputs(tmp_path: Path, settings: Settings, **extra) -> Path:
    """Write ~/.refinery/<stage>.json the way the CLI merges terraform outputs."""
    doc = {
        "stage": {"value": settings.stage},
        "account_id": {"value": settings.account_id},
        "region": {"value": settings.region},
        "table": {"value": settings.table},
        "buckets": {"value": settings.buckets},
        "state_machine_arn": {"value": settings.state_machine_arn},
    }
    doc.update({k: {"value": v} for k, v in extra.items()})
    p = tmp_path / f"{settings.stage}.json"
    p.write_text(json.dumps(doc))
    return p


def completed(
    stdout: str = "", returncode: int = 0, stderr: str = ""
) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class FakeTerraform:
    """Stands in for terraform._exec. Remembers every command; applies change state in moto S3."""

    def __init__(self, settings: Settings, creates: int = 3) -> None:
        self.settings = settings
        self.stage = settings.stage
        self.calls: list[list[str]] = []
        self.envs: list[dict] = []
        self.creates = creates
        self.destroy_types = {
            "core": ["aws_s3_bucket", "aws_s3_bucket", "aws_dynamodb_table", "aws_kms_key"],
        }
        self.hooks: dict[str, callable] = {}
        self.version = "1.10.3"
        self.aws_version = "aws-cli/2.15.0 Python/3.11 Darwin/24 exe/arm64"
        self.fail_on: str | None = None
        self.outputs = self._default_outputs()

    def _default_outputs(self) -> dict[str, dict]:
        s = self.settings
        v = lambda x: {"value": x, "type": "string", "sensitive": False}  # noqa: E731
        return {
            "core": {
                "stage": v(s.stage), "account_id": v(s.account_id), "region": v(s.region),
                "table": v(s.table), "buckets": v(s.buckets),
                "platform_kms_key_arn": v("arn:aws:kms:us-west-2:123456789012:key/platform"),
                "data_role_arn": v("arn:aws:iam::123456789012:role/data"),
            },
            "observability": {"sns_notice_arn": v("arn:aws:sns:us-west-2:123456789012:notice"),
                              "sns_urgent_arn": v("arn:aws:sns:us-west-2:123456789012:urgent")},
            "ingestion": {
                "state_machine_arn": v(s.state_machine_arn), "intake_dlq_name": v("intake-dlq"),
                "function_names": {"value": ["fn-a", "fn-b"]},
                "link_broker_url": v("https://broker.example.test/"),
                "ner": v("comprehend"), "recall_threshold": {"value": 0.99},
                "prelabel_model_id": v("us.test-model"),
            },
            "labeling": {"private_workteam_arn": v("arn:aws:sagemaker:us-west-2:1:workteam/p"),
                         "labeling_role_arn": v("arn:aws:iam::1:role/l")},
            "training": {"training_role_arn": v("arn:aws:iam::1:role/t"),
                         "training_image_uri": v("image:tag")},
        }  # fmt: skip

    # -- helpers ---------------------------------------------------------------------------
    @staticmethod
    def _component(cmd: list[str]) -> str | None:
        for a in cmd:
            if a.startswith("-chdir="):
                return Path(a.split("=", 1)[1]).name
        return None

    @staticmethod
    def _sub(cmd: list[str]) -> str:
        return next(a for a in cmd[1:] if not a.startswith("-"))

    def commands(self, sub: str, comp: str | None = None) -> list[list[str]]:
        return [
            c for c in self.calls
            if c[0] == "terraform" and self._sub(c) == sub and (comp is None or self._component(c) == comp)
        ]  # fmt: skip

    def applied(self) -> list[str]:
        """Plan files applied, in order."""
        return [Path(c[-1]).name for c in self.commands("apply") if c[-1].endswith(".tfplan")]

    def _set_state(self, comp: str, up: bool) -> None:
        n = 3 if up else 0
        boto3.client("s3", region_name=REGION).put_object(
            Bucket=STATE_BUCKET,
            Key=f"refinery/{self.stage}/{comp}.tfstate",
            Body=json.dumps({"resources": [{"instances": [{}] * n}] if n else []}),
        )

    def is_up(self, comp: str) -> bool:
        return terraform.state_info(
            Context(stage=self.stage, stage_settings=StageSettings(stage=self.stage, region=REGION),
                    session=boto3.Session(region_name=REGION), config_dir=Path("/nonexistent")),
            ACCOUNT, comp,
        )["up"]  # fmt: skip

    def mark_up(self, *comps: str) -> None:
        boto3.client("s3", region_name=REGION).create_bucket(
            Bucket=STATE_BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        ) if not self._bucket_exists() else None
        for c in comps:
            self._set_state(c, True)

    def _bucket_exists(self) -> bool:
        try:
            boto3.client("s3", region_name=REGION).head_bucket(Bucket=STATE_BUCKET)
            return True
        except Exception:
            return False

    # -- the fake itself -------------------------------------------------------------------
    def __call__(self, cmd, *, cwd=None, envvars=None, stream=False):
        self.calls.append(list(cmd))
        self.envs.append(dict(envvars or {}))
        if self.fail_on and any(self.fail_on in part for part in cmd):
            return completed(returncode=1, stderr=f"boom: {self.fail_on}")
        tool = cmd[0]
        if tool == "aws":
            if "--version" in cmd:
                return completed(stderr=self.aws_version)
            return completed()
        if tool != "terraform":
            return completed()
        if cmd[1] == "version":
            return completed(json.dumps({"terraform_version": self.version}))
        sub = self._sub(cmd)
        comp = self._component(cmd)
        if comp == "bootstrap" and sub == "apply":
            self.mark_up()  # creates the state bucket only
            return completed()
        if sub == "init":
            return completed()
        if sub == "plan":
            pf = next(a for a in cmd if a.startswith("-out=")).split("=", 1)[1]
            Path(pf).write_text("plan")
            return completed()
        if sub == "show":
            pf = cmd[-1]
            return completed(json.dumps(self._plan_json(comp, pf)))
        if sub == "apply":
            plan_file = Path(cmd[-1])
            if "apply" in self.hooks:
                self.hooks["apply"](comp, plan_file)
            self._set_state(comp, up=not plan_file.name.endswith(".destroy.tfplan"))
            return completed()
        if sub == "output":
            return completed(json.dumps(self.outputs.get(comp, {})))
        return completed()

    def _plan_json(self, comp: str, plan_file: str) -> dict:
        name = Path(plan_file).name
        if name.endswith(".destroy.tfplan"):
            types = self.destroy_types.get(comp, ["aws_lambda_function", "aws_iam_role"])
            changes = [{"type": t, "change": {"actions": ["delete"]}} for t in types]
        elif self.is_up(comp):
            changes = [{"type": "aws_x", "change": {"actions": ["no-op"]}}]
            if comp == "core":  # the force_destroy flag flip before a destroy
                changes = [{"type": "aws_s3_bucket", "change": {"actions": ["update"]}}]
        else:
            changes = [{"type": f"aws_{comp}_thing", "change": {"actions": ["create"]}}
                       for _ in range(self.creates)]  # fmt: skip
        return {"resource_changes": changes}


# -- seed data --------------------------------------------------------------------------------
def categories() -> tuple[str, ...]:
    from refinery.dataset_types import registry

    return registry.get("support-tickets").categories


def ticket(sid: str, rid: str, i: int, label: str | None = None, source: str = "bitext") -> Record:
    """A cleaned support-ticket record; bitext records carry their known category."""
    cats = categories()
    truth = cats[i % (len(cats) - 1)]
    return Record(
        record_id=f"{rid}-{i:07d}",
        dataset_type="support-tickets",
        supplier_id=sid,
        run_id=rid,
        source=source,
        source_ref=f"{source}:{i}",
        content={
            "messages": [
                {"role": "customer", "text": f"Customer message number {i} about {truth}"},
                {"role": "agent", "text": f"Agent reply {i}"},
            ]
        },
        deid={
            "policy": "x",
            "detectors": [],
            "entities": 1,
            "by_type": {"PERSON": 1},
            "mode": "surrogate",
        },
        labels={"truth": {"issue-category": truth}} if source == "bitext" else None,
        rights={"grant_id": "grt_x", "uses": ["training"]},
    )


def seed_clean(
    settings: Settings, sid: str, rid: str, n: int, per_shard: int = 100
) -> list[Record]:
    st = Storage(settings)
    recs = [ticket(sid, rid, i) for i in range(n)]
    for s in range(0, n, per_shard):
        chunk = recs[s : s + per_shard]
        st.put_jsonl_gz(
            Zone.CLEAN,
            object_key(Zone.CLEAN, sid, rid, "shards", f"{s // per_shard:05d}.jsonl.gz"),
            [r.model_dump(mode="json") for r in chunk],
        )
        st.put_json(Zone.CLEAN, object_key(Zone.CLEAN, sid, rid, "deid", f"{s // per_shard:05d}.json"),
                    {"records": len(chunk), "chars": 1000, "seconds": 2.0})  # fmt: skip
    return recs


def seed_prelabels(
    settings: Settings, sid: str, rid: str, recs: list[Record], wrong_every: int = 0
):
    """Model judgments; every `wrong_every`-th record gets a wrong, low-confidence label."""
    import gzip

    cats = categories()
    out = []
    for i, r in enumerate(recs):
        truth = r.labels["truth"]["issue-category"]
        wrong = wrong_every and i % wrong_every == 0
        value = cats[(cats.index(truth) + 1) % len(cats)] if wrong else truth
        out.append(Judgment(record_id=r.record_id, task="issue-category", value=value,
                            source="model", tier="model", model_id="m", prompt_version=1,
                            confidence=0.4 if wrong else 0.95, job_id=f"pre-{rid}",
                            at=datetime.now(UTC)))  # fmt: skip
    Storage(settings).put_bytes(
        Zone.LABELED, object_key(Zone.LABELED, sid, rid, "prelabel", "00000.jsonl.gz"),
        gzip.compress(ledger.to_lines(out).encode()),
    )  # fmt: skip
    return out


def make_supplier_with_grant(settings: Settings, name="Acme", **grant):
    ctl = Control(settings)
    sid = h.create_supplier(settings, ctl, name)
    g = h.add_grant(ctl, sid, **grant)
    return ctl, sid, g
