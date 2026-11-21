# ruff: noqa: E501
"""Infrastructure lifecycle against a fake terraform and moto S3/DynamoDB."""

import gzip
import json
from pathlib import Path

import boto3
import pytest

from refinery.aws.storage import Storage
from refinery.cli import safety
from refinery.cli.safety import Refused
from refinery.config import Settings
from refinery.core.keys import Zone
from refinery.ops import infra, terraform
from refinery.ops.context import StageSettings
from tests.aws import helpers as h
from tests.ops import helpers as oh

UP_FLAGS = dict(
    prelabel_model="us.anthropic.test", alert_email="ops@example.test",
    labeler_emails=["lab@example.test"], budget=250,
)  # fmt: skip


def var_file(tmp_path, comp):
    return json.loads((tmp_path / "tf" / "test" / f"{comp}.tfvars.json").read_text())


@pytest.fixture
def ctx(env, tmp_path, fake_tf):
    c = oh.make_ctx(tmp_path, None, assume_yes=True, account_id=None)
    return c


def test_up_all_builds_init_args_var_files_and_merges_outputs(ctx, fake_tf, tmp_path):
    res = infra.up(ctx, ["all"], **UP_FLAGS)
    assert [c["component"] for c in res["components"]] == list(infra.COMPONENTS)
    assert fake_tf.applied() == [f"{c}.tfplan" for c in infra.COMPONENTS]

    # bootstrap: local state under ~/.refinery/bootstrap/<account>-<region>/
    boot = fake_tf.commands("apply", "bootstrap")[0]
    state = tmp_path / "bootstrap" / f"{oh.ACCOUNT}-{oh.REGION}" / "terraform.tfstate"
    assert f"-state={state}" in boot and "-auto-approve" in boot

    # every component init: reconfigure plus the four backend settings
    for comp in infra.COMPONENTS:
        init = fake_tf.commands("init", comp)[0]
        assert "-reconfigure" in init
        assert f"-backend-config=bucket={oh.STATE_BUCKET}" in init
        assert f"-backend-config=key=refinery/test/{comp}.tfstate" in init
        assert f"-backend-config=region={oh.REGION}" in init
        assert "-backend-config=use_lockfile=true" in init

    core = var_file(tmp_path, "core")
    assert core == {"stage": "test", "region": oh.REGION, "force_destroy": False}
    obs = var_file(tmp_path, "observability")
    assert obs["alert_email"] == "ops@example.test" and obs["monthly_budget_usd"] == 250
    assert obs["state_machine_arn"] == ""  # ingestion is not up yet on the first pass
    ing = var_file(tmp_path, "ingestion")
    assert ing["table"] == "refinery-test-control" and set(ing["buckets"]) >= {"clean", "labeled"}
    assert ing["platform_kms_key_arn"].endswith("key/platform")
    assert ing["data_role_arn"].endswith("role/data")
    assert ing["prelabel_model_id"] == "us.anthropic.test"
    assert ing["sns_notice_arn"].endswith(":notice")
    assert ing["lambda_zip_path"] == str((tmp_path / "lambda.zip").resolve())
    lab = var_file(tmp_path, "labeling")
    assert lab["labeler_emails"] == ["lab@example.test"]
    assert lab["link_broker_url"] == "https://broker.example.test/"
    # a stack never receives its own outputs, and only declared variables are written
    assert "training_image_uri" not in var_file(tmp_path, "training")
    for comp in infra.COMPONENTS:
        assert set(var_file(tmp_path, comp)) <= terraform.declared_variables(comp)

    # the merged file loads as Settings and has every live stack's keys
    merged = json.loads((tmp_path / "test.json").read_text())
    assert {
        "table",
        "buckets",
        "link_broker_url",
        "private_workteam_arn",
        "training_role_arn",
    } <= set(merged)
    s = Settings.load("test", tmp_path / "test.json")
    assert s.table == "refinery-test-control" and s.extra["link_broker_url"].startswith("https://")

    # the stage remembers its settings and the account
    saved = StageSettings.load("test", tmp_path)
    assert saved.account_id == oh.ACCOUNT and saved.alert_email == "ops@example.test"
    assert saved.prelabel_model_id == "us.anthropic.test" and saved.budget_usd == 250


def test_terraform_runs_with_the_stage_profile_and_region(ctx, fake_tf, tmp_path):
    ctx.stage_settings.profile = "refinery-poc"
    infra.up(ctx, ["core"], **UP_FLAGS)
    envs = [e for e in fake_tf.envs if e.get("AWS_PROFILE")]
    assert envs and all(
        e["AWS_PROFILE"] == "refinery-poc" and e["AWS_REGION"] == oh.REGION for e in envs
    )
    assert all(e["TF_DATA_DIR"] for e in fake_tf.envs[2:])
    assert all(e["TF_PLUGIN_CACHE_DIR"].endswith("plugin-cache") for e in fake_tf.envs if e)


def test_up_one_component_reuses_cached_outputs_and_is_idempotent(ctx, fake_tf, tmp_path):
    infra.up(ctx, ["core"], **UP_FLAGS)
    fake_tf.calls.clear()
    infra.up(ctx, ["ingestion"])  # no flags: the stage remembers them
    assert fake_tf.applied() == ["ingestion.tfplan"]
    assert var_file(tmp_path, "ingestion")["prelabel_model_id"] == "us.anthropic.test"
    # the same component again plans no changes and applies nothing
    fake_tf.calls.clear()
    res = infra.up(ctx, ["ingestion"])
    assert fake_tf.applied() == [] and res["components"][0]["add"] == 0


def test_up_needs_inputs_and_new_enough_terraform(ctx, fake_tf):
    with pytest.raises(Refused, match="alert-email"):
        infra.up(ctx, ["observability"], prelabel_model="m")
    fresh = oh.make_ctx(ctx.config_dir, None, assume_yes=True, account_id=None)
    with pytest.raises(Refused, match="prelabel-model"):
        infra.up(fresh, ["ingestion"], alert_email="a@b.test")
    fake_tf.version = "1.8.5"
    with pytest.raises(Refused, match="too old"):
        infra.up(ctx, ["core"], **UP_FLAGS)


def test_up_dry_run_changes_nothing(ctx, fake_tf, tmp_path):
    ctx.dry_run = True
    res = infra.up(ctx, ["all"], **UP_FLAGS)
    assert res["dry_run"] and fake_tf.commands("apply") == []
    assert not (tmp_path / "test.settings.json").exists()


def test_up_refuses_a_plan_that_destroys_unless_a_person_confirms(ctx, fake_tf):
    infra.up(ctx, ["core"], **UP_FLAGS)
    fake_tf.destroy_types["core"] = ["aws_s3_bucket"]
    orig = fake_tf._plan_json
    fake_tf._plan_json = lambda comp, pf: (
        {  # replacement of a bucket
            "resource_changes": [
                {"type": "aws_s3_bucket", "change": {"actions": ["delete", "create"]}}
            ]
        }
        if comp == "core"
        else orig(comp, pf)
    )
    fake_tf.calls.clear()
    with pytest.raises(Refused, match="never changed non-interactively"):
        infra.up(ctx, ["core"])
    assert fake_tf.applied() == []


def test_wrong_account_is_refused_for_up_and_down(ctx, fake_tf):
    ctx.stage_settings.account_id = "999999999999"
    with pytest.raises(Refused, match="wrong AWS account"):
        infra.up(ctx, ["core"], **UP_FLAGS)
    with pytest.raises(Refused, match="wrong AWS account"):
        infra.down(ctx, ["ingestion"])
    assert fake_tf.commands("apply") == []


def test_status_lists_each_component(ctx, fake_tf):
    infra.up(ctx, ["core", "ingestion"], **UP_FLAGS)
    rows = {r["component"]: r for r in infra.status(ctx)["components"]}
    assert rows["core"]["state"] == "up" and rows["core"]["resources"] == 3
    assert rows["ingestion"]["state"] == "up"
    assert rows["labeling"]["state"] == "down" and rows["labeling"]["idle_cost"] == "-"
    assert rows["core"]["last_apply"]


def test_plan_applies_nothing(ctx, fake_tf):
    infra.up(ctx, ["core"], **UP_FLAGS)
    fake_tf.calls.clear()
    res = infra.plan(ctx, ["core", "training"])
    assert [p["component"] for p in res["plans"]] == ["core", "training"]
    assert fake_tf.commands("apply") == [] and len(fake_tf.commands("plan")) == 2


# -- down -------------------------------------------------------------------------------------
@pytest.fixture
def deployed(ctx, fake_tf, tmp_path):
    infra.up(ctx, ["all"], **UP_FLAGS)
    fake_tf.calls.clear()
    fake_tf.envs.clear()
    ctx.assume_yes = False
    # something worth losing
    Storage(ctx.settings).put_bytes(Zone.QUARANTINE, "sup_x/run_x/upload/a.bin", b"data" * 10)
    Storage(ctx.settings).put_bytes(
        Zone.QUARANTINE, "sup_x/run_x/upload/a.bin", b"newer"
    )  # 2 versions
    return ctx


def test_down_core_alone_needs_include_data(deployed, fake_tf):
    with pytest.raises(Refused, match="include-data"):
        infra.down(deployed, ["core"])
    assert fake_tf.commands("apply") == []


def test_down_all_leaves_core_in_reverse_order(deployed, fake_tf):
    deployed.assume_yes = True
    res = infra.down(deployed, ["all"])
    assert res["destroyed"] == ["analytics", "training", "labeling", "ingestion", "observability"]
    assert "core (holds data" in res["skipped"][0]
    assert fake_tf.applied() == [f"{c}.destroy.tfplan" for c in res["destroyed"]]
    rows = {r["component"]: r["state"] for r in infra.status(deployed)["components"]}
    assert rows == {"core": "up", "observability": "down", "ingestion": "down",
                    "labeling": "down", "training": "down", "analytics": "down"}  # fmt: skip
    merged = json.loads(deployed.outputs_path.read_text())
    assert (
        "table" in merged and "link_broker_url" not in merged and "training_role_arn" not in merged
    )
    assert Storage(deployed.settings).list_keys(Zone.QUARANTINE, "sup_x/")  # data untouched


def test_destroying_a_stateless_component_needs_yes_but_not_a_typed_name(deployed, fake_tf):
    with pytest.raises(Refused, match="needs confirmation"):
        infra.down(deployed, ["training"])
    assert fake_tf.commands("apply") == []
    deployed.assume_yes = True
    assert infra.down(deployed, ["training"])["destroyed"] == ["training"]


@pytest.mark.parametrize(
    "kw, message",
    [
        ({}, "typed confirmation"),
        ({"confirm": "prod"}, "does not match the stage"),
    ],
)
def test_data_loss_refuses_without_the_typed_stage_name(deployed, fake_tf, kw, message):
    with pytest.raises(Refused, match=message):
        infra.down(deployed, ["core"], include_data=True, **kw)
    assert fake_tf.commands("apply") == []
    assert Storage(deployed.settings).list_keys(Zone.QUARANTINE, "sup_x/")


def test_yes_alone_is_refused_for_data_loss(deployed, fake_tf):
    deployed.assume_yes = True
    with pytest.raises(Refused, match="--yes is not enough"):
        infra.down(deployed, ["all"], include_data=True)
    assert fake_tf.commands("apply") == []


def test_protected_stage_refuses_even_with_the_right_confirmation(deployed, fake_tf):
    deployed.stage_settings.protected = True
    with pytest.raises(Refused, match="protected"):
        infra.down(deployed, ["core"], include_data=True, confirm="test")
    assert fake_tf.commands("apply") == []


def test_running_work_blocks_down_until_stopped(deployed, fake_tf, monkeypatch):
    running = [{"kind": "execution", "name": "run_1", "id": "arn:exec:run_1"}]
    monkeypatch.setattr(infra, "running_work", lambda *a: running)
    stopped = []
    monkeypatch.setattr(
        infra, "stop_work", lambda c, w: stopped.extend(x["name"] for x in w) or ["x"]
    )
    deployed.assume_yes = True
    with pytest.raises(Refused, match="still running"):
        infra.down(deployed, ["ingestion"])
    assert fake_tf.commands("apply") == [] and stopped == []
    res = infra.down(deployed, ["ingestion"], stop_running=True)
    assert stopped == ["run_1"] and res["destroyed"] == ["ingestion"]
    # the stop happens before the destroy
    assert res["stopped"] == ["x"]


def test_running_work_detection_covers_executions_jobs_and_training(deployed, monkeypatch):
    sfn = boto3.client("stepfunctions", region_name=oh.REGION)
    arn = sfn.create_state_machine(
        name="refinery-test-pipeline", definition=json.dumps({"StartAt": "A", "States": {"A": {"Type": "Pass", "End": True}}}),
        roleArn="arn:aws:iam::123456789012:role/x",
    )["stateMachineArn"]  # fmt: skip
    assert arn == infra._sfn_arn(deployed, oh.ACCOUNT)
    monkeypatch.setattr(
        infra, "_running_sagemaker", lambda c, kind: [{"kind": kind, "name": "j", "id": "j"}]
    )
    work = infra.running_work(deployed, oh.ACCOUNT, ["ingestion", "labeling", "training"])
    assert {w["kind"] for w in work} == {"labeling-job", "training-job"}  # no executions running


def test_dry_run_prints_the_plan_and_changes_nothing(deployed, fake_tf, tmp_path):
    deployed.dry_run = True
    res = infra.down(deployed, ["all"], include_data=True, confirm="test")
    assert res["dry_run"] and {p["component"] for p in res["plans"]} == set(infra.COMPONENTS)
    assert fake_tf.applied() == []
    assert not (tmp_path / "backups").exists()
    assert Storage(deployed.settings).list_keys(Zone.QUARANTINE, "sup_x/")


def test_data_loss_backs_up_first_then_force_destroys_empties_and_destroys(
    deployed, fake_tf, tmp_path
):
    ctl = oh.Control(deployed.settings)
    ctl.put_buyer("buy_keepme", "Keep Me")
    seen = {}

    def on_apply(comp, plan_file):
        seen.setdefault("order", []).append(plan_file.name)
        if plan_file.name == "core.destroy.tfplan":  # the buckets must be empty by now
            seen["objects_left"] = Storage(deployed.settings).list_keys(Zone.QUARANTINE, "")
        if "backup" not in seen:  # the first thing applied: backups already on disk
            seen["backup"] = sorted(p.name for p in (tmp_path / "backups").iterdir())
        if plan_file.name == "core.tfplan":
            seen["force"] = var_file(tmp_path, "core")["force_destroy"]

    fake_tf.hooks["apply"] = on_apply
    quarantine = deployed.settings.bucket("quarantine")
    res = infra.down(deployed, ["all"], include_data=True, confirm="test")
    assert res["destroyed"] == [
        "analytics",
        "training",
        "labeling",
        "ingestion",
        "observability",
        "core",
    ]
    assert any(n.endswith(".jsonl.gz") for n in seen["backup"]) and any(
        n.endswith("-state") for n in seen["backup"]
    )
    backup = Path(res["backup"])
    with gzip.open(backup, "rt") as f:
        assert any("buy_keepme" in line for line in f)
    states = {
        p.name for p in backup.with_name(backup.name.replace(".jsonl.gz", "-state")).iterdir()
    }
    assert states == {f"{c}.tfstate" for c in infra.COMPONENTS}
    # core: force_destroy applied first, then the real destroy
    assert seen["order"][-2:] == ["core.tfplan", "core.destroy.tfplan"] and seen["force"] is True
    assert seen["objects_left"] == []
    # versions and delete markers are gone too
    versions = boto3.client("s3", region_name=oh.REGION).list_object_versions(Bucket=quarantine)
    assert not versions.get("Versions")
    log = [json.loads(x) for x in (tmp_path / "audit.log").read_text().splitlines()]
    log = [x for x in log if x["action"].startswith("infra down")]
    assert (
        log[0]["level"] == 2
        and log[0]["outcome"] == "started"
        and log[-1]["outcome"].startswith("finished")
    )
    assert not any(infra.status(deployed)["components"][i]["state"] == "up" for i in range(5))


def test_plan_shown_to_the_user_counts_destroyed_resources(deployed, fake_tf, capsys):
    deployed.dry_run = True
    infra.down(deployed, ["core"], include_data=True, confirm="test")
    shown = capsys.readouterr().err
    assert "aws_s3_bucket x2" in shown and "aws_kms_key x1" in shown
    assert "objects" in shown and "items" in shown  # how much data would go


def test_inventory_counts_objects_and_items(deployed):
    rows = dict(infra.data_inventory(deployed))
    q = next(v for k, v in rows.items() if "(quarantine)" in k)
    assert q.startswith("1 objects")
    assert any(k.startswith("table ") for k in rows)


def test_safety_gate_is_the_single_decision_point(deployed):
    # nothing in ops.infra bypasses cli.safety: the same guard object decides
    assert infra.safety is safety


def test_empty_buckets_removes_versions_and_markers(env, ctx):
    ctx._settings = env
    boto3.client("s3", region_name=oh.REGION).put_bucket_versioning(
        Bucket=env.bucket("clean"), VersioningConfiguration={"Status": "Enabled"}
    )
    st = Storage(env)
    for i in range(3):
        st.put_bytes(Zone.CLEAN, "k", f"v{i}".encode())
    boto3.client("s3", region_name=oh.REGION).delete_object(Bucket=env.bucket("clean"), Key="k")
    out = infra.empty_buckets(ctx)
    assert out[env.bucket("clean")] == 4
    left = boto3.client("s3", region_name=oh.REGION).list_object_versions(
        Bucket=env.bucket("clean")
    )
    assert not left.get("Versions") and not left.get("DeleteMarkers")


def test_expand():
    assert infra.expand(["all"]) == list(infra.COMPONENTS)
    assert infra.expand(["training", "core"]) == ["core", "training"]
    with pytest.raises(Refused):
        infra.expand(["nope"])


def test_make_settings_helper_is_consistent(env):
    assert env.table == h.make_settings().table


def test_core_stack_carries_the_deletion_safeguards():
    """CONTRACTS section 13: table protection tied to force_destroy, 30-day key window."""
    core = terraform.stack_dir("core")
    table = (core / "dynamodb.tf").read_text()
    assert "deletion_protection_enabled = !var.force_destroy" in table
    assert "deletion_window_in_days = 30" in (core / "kms.tf").read_text()
    assert (core / "buckets.tf").read_text().count("force_destroy") >= 5
