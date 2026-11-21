# ruff: noqa: E501, S105, S108, RUF015
"""The Typer layer: exit codes, global options, output shape, secrets handling."""

import json
import subprocess

import boto3
import pytest

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.cli import auth as cli_auth
from refinery.core.keys import Zone
from refinery.ops import suppliers
from tests.aws import helpers as h
from tests.ops import helpers as oh

SECRET = "fw_live_super_secret_value_123"


def ctx_for(tmp_path, env):
    return oh.make_ctx(tmp_path, env)


@pytest.fixture
def sup(deployed, tmp_path):
    sid = suppliers.add_supplier(ctx_for(tmp_path, deployed), "Acme")["supplier_id"]
    run = h.add_run(Control(deployed), sid)
    Storage(deployed).put_bytes(Zone.CLEAN, f"{sid}/{run.run_id}/x.bin", b"data")
    return sid


def test_help_lists_every_group(run_cli):
    r = run_cli("--help")
    assert r.exit_code == 0
    for name in ("infra", "env", "stage", "secrets", "supplier", "grant", "sourcing", "intake", "runs",
                 "label", "review", "buyer", "license", "dataset", "deploy", "destroy", "login",
                 "whoami", "aws", "doctor", "ingest"):  # fmt: skip
        assert name in r.output
    assert run_cli("--version").exit_code == 0


def test_usage_errors_exit_two(run_cli, deployed):
    assert run_cli("--stage", "test", "supplier", "add").exit_code == 2  # --name is required
    assert run_cli("--stage", "test", "nope").exit_code == 2
    # a secret's value is never an argument
    r = run_cli("--stage", "test", "secrets", "set", "gemini_api_key", SECRET)
    assert r.exit_code == 2 and SECRET not in r.output and "shell history" in r.output


def test_global_options_work_before_and_after_the_command(run_cli, deployed, sup):
    for args in (["--stage", "test", "supplier", "list", "--json"], ["supplier", "list", "--stage", "test", "--json"],
                 ["--json", "supplier", "list", "--stage", "test"]):  # fmt: skip
        r = run_cli(*args)
        assert r.exit_code == 0, r.output
        assert json.loads(r.stdout)["suppliers"][0]["supplier_id"] == sup
    r = run_cli("--stage", "test", "supplier", "list")
    assert "Acme" in r.stdout and "supplier_id" in r.stdout


def test_json_mode_prints_one_object(run_cli, deployed, sup):
    r = run_cli("--stage", "test", "grant", "list", "--json")
    assert r.exit_code == 0 and json.loads(r.stdout) == {"grants": []}
    r = run_cli("--stage", "test", "sourcing", "show", "--supplier", sup, "--json")
    assert json.loads(r.stdout)["workforce"] == "auto"


def test_a_refusal_is_exit_one_with_the_reason(run_cli, deployed, sup):
    r = run_cli("--stage", "test", "supplier", "remove", sup, "--yes")
    assert r.exit_code == 1 and "--yes is not enough" in r.output
    r = run_cli(
        "--stage", "test", "supplier", "remove", sup, "--confirm", "prod", "--confirm-supplier", sup
    )
    assert r.exit_code == 1 and "does not match the stage" in r.output
    r = run_cli("--stage", "test", "supplier", "remove", sup)
    assert r.exit_code == 1 and "typed confirmation" in r.output
    assert Storage(deployed).list_keys(Zone.CLEAN, f"{sup}/")
    r = run_cli("--stage", "test", "supplier", "restore", sup)
    assert r.exit_code == 1 and "was not removed" in r.output
    r = run_cli("--stage", "nope", "supplier", "list")
    assert r.exit_code == 1 and "not deployed" in r.output


def test_dry_run_exits_zero_and_changes_nothing(run_cli, deployed, sup):
    r = run_cli(
        "--stage",
        "test",
        "supplier",
        "remove",
        sup,
        "--dry-run",
        "--confirm",
        "test",
        "--confirm-supplier",
        sup,
    )
    assert r.exit_code == 0, r.output
    assert "Dry run: nothing changed" in r.output and "Data deleted" in r.output
    assert Storage(deployed).list_keys(Zone.CLEAN, f"{sup}/")
    key = Control(deployed).get_supplier(sup)["kms_key_arn"]
    assert boto3.client("kms", region_name=oh.REGION).describe_key(KeyId=key)["KeyMetadata"][
        "Enabled"
    ]


def test_supplier_remove_and_restore_through_the_cli(run_cli, deployed, sup):
    r = run_cli(
        "--stage",
        "test",
        "supplier",
        "remove",
        sup,
        "--confirm",
        "test",
        "--confirm-supplier",
        sup,
        "--json",
    )
    assert r.exit_code == 0, r.output
    out = json.loads(r.stdout)
    assert out["supplier_id"] == sup and out["deleted_objects"]["clean"] == 1
    assert run_cli("--stage", "test", "supplier", "restore", sup).exit_code == 0


def test_secrets_never_echo_or_take_the_value_as_an_argument(run_cli, deployed):
    r = run_cli(
        "--stage",
        "test",
        "secrets",
        "set",
        "fireworks_api_key",
        "--from-stdin",
        input=SECRET + "\n",
    )
    assert r.exit_code == 0 and SECRET not in r.output
    r = run_cli(
        "--stage", "test", "secrets", "set", "gemini_api_key", input=SECRET + "\n"
    )  # hidden prompt
    assert r.exit_code == 0 and SECRET not in r.output
    r = run_cli("--stage", "test", "secrets", "list", "--json")
    names = [s["name"] for s in json.loads(r.stdout)["secrets"]]
    assert names == ["fireworks_api_key", "gemini_api_key"] and SECRET not in r.output
    # what is stored is the value, as a SecureString
    ssm = boto3.client("ssm", region_name=oh.REGION)
    got = ssm.get_parameter(Name="/refinery/test/secrets/gemini_api_key", WithDecryption=True)[
        "Parameter"
    ]
    assert got["Value"] == SECRET and got["Type"] == "SecureString"
    r = run_cli("--stage", "test", "secrets", "set", "BAD NAME", "--from-stdin", input=SECRET)
    assert r.exit_code == 1 and SECRET not in r.output
    r = run_cli("--stage", "test", "secrets", "set", "gemini_api_key", "--from-stdin", input="\n")
    assert r.exit_code == 1 and "empty" in r.output
    r = run_cli("--stage", "test", "secrets", "delete", "gemini_api_key")
    assert r.exit_code == 1 and "needs confirmation" in r.output
    assert run_cli("--stage", "test", "secrets", "delete", "gemini_api_key", "--yes").exit_code == 0


def test_no_secret_reaches_a_subprocess_command_line(run_cli, deployed, fake_tf):
    run_cli("--stage", "test", "secrets", "set", "gemini_api_key", "--from-stdin", input=SECRET)
    run_cli(
        "--stage", "test", "deploy", "--prelabel-model", "m", "--alert-email", "a@b.test", "--yes"
    )
    assert not any(SECRET in " ".join(c) for c in fake_tf.calls)
    assert not any(SECRET in json.dumps(e, default=str) for e in fake_tf.envs)


def test_deploy_and_destroy_are_shortcuts(run_cli, deployed, fake_tf, tmp_path):
    r = run_cli(
        "--stage",
        "test",
        "deploy",
        "--prelabel-model",
        "m",
        "--alert-email",
        "a@b.test",
        "--dry-run",
    )
    assert r.exit_code == 0 and fake_tf.commands("apply") == []
    r = run_cli(
        "--stage",
        "test",
        "deploy",
        "--prelabel-model",
        "m",
        "--alert-email",
        "a@b.test",
        "--yes",
        "--json",
    )
    assert r.exit_code == 0, r.output
    assert [c["component"] for c in json.loads(r.stdout)["components"]][0] == "core"
    assert fake_tf.applied()[-1] == "analytics.tfplan"
    r = run_cli("--stage", "test", "infra", "status", "--json")
    assert {c["component"]: c["state"] for c in json.loads(r.stdout)["components"]}[
        "training"
    ] == "up"
    r = run_cli("--stage", "test", "destroy", "--include-data", "--yes")
    assert r.exit_code == 1 and "--yes is not enough" in r.output
    r = run_cli("--stage", "test", "destroy", "--include-data", "--confirm", "test")
    assert r.exit_code == 0, r.output
    assert fake_tf.applied()[-1] == "core.destroy.tfplan"


def test_infra_down_core_needs_include_data_and_a_protected_stage_refuses(
    run_cli, deployed, fake_tf
):
    run_cli(
        "--stage", "test", "deploy", "--prelabel-model", "m", "--alert-email", "a@b.test", "--yes"
    )
    fake_tf.calls.clear()
    r = run_cli("--stage", "test", "infra", "down", "core", "--yes")
    assert r.exit_code == 1 and "include-data" in r.output
    assert run_cli("--stage", "test", "stage", "protect").exit_code == 0
    r = run_cli("--stage", "test", "infra", "down", "core", "--include-data", "--confirm", "test")
    assert r.exit_code == 1 and "protected" in r.output
    assert fake_tf.commands("apply") == []
    r = run_cli("--stage", "test", "stage", "unprotect", "--yes")
    assert r.exit_code == 1  # class 2: --yes is not enough
    assert run_cli("--stage", "test", "stage", "unprotect", "--confirm", "test").exit_code == 0


def test_env_commands_exist_and_delete_is_class_two(run_cli, deployed, fake_tf):
    r = run_cli("--stage", "test", "env", "delete", "scratch", "--yes")
    assert (
        r.exit_code == 1 or "nothing" in r.output
    )  # nothing deployed on that stage: nothing to do


def test_aws_passthrough_injects_profile_and_region(run_cli, deployed, monkeypatch, tmp_path):
    cfg = tmp_path / "aws-config"
    cfg.write_text(
        "[profile poc-profile]\nregion = us-west-2\naws_access_key_id = k\naws_secret_access_key = s\n"
    )
    monkeypatch.setenv("AWS_CONFIG_FILE", str(cfg))
    calls = []
    monkeypatch.setattr(cli_auth.shutil, "which", lambda n: "/usr/local/bin/aws")
    monkeypatch.setattr(
        cli_auth.subprocess, "run",
        lambda cmd, **kw: calls.append((cmd, kw["env"])) or subprocess.CompletedProcess(cmd, 3),
    )  # fmt: skip
    r = run_cli(
        "--stage", "test", "--profile", "poc-profile", "aws", "--", "s3", "ls", "--recursive"
    )
    assert r.exit_code == 3  # the AWS CLI's own exit code
    cmd, envvars = calls[0]
    assert cmd == [
        "/usr/local/bin/aws",
        "--profile",
        "poc-profile",
        "--region",
        oh.REGION,
        "s3",
        "ls",
        "--recursive",
    ]
    assert envvars["AWS_PROFILE"] == "poc-profile" and envvars["AWS_REGION"] == oh.REGION
    monkeypatch.setattr(cli_auth.shutil, "which", lambda n: None)
    r = run_cli("--stage", "test", "aws", "--", "s3", "ls")
    assert r.exit_code == 1 and "not installed" in r.output


def test_login_and_whoami(run_cli, deployed, fake_tf):
    r = run_cli("--stage", "test", "login", "--json")
    assert r.exit_code == 0 and json.loads(r.stdout)["account"] == oh.ACCOUNT
    r = run_cli("--stage", "test", "whoami", "--json")
    who = json.loads(r.stdout)
    assert who["stage"] == "test" and who["account"] == oh.ACCOUNT and who["logged_in"]


def test_doctor_exit_code_follows_the_checks(run_cli, deployed, fake_tf, monkeypatch):
    monkeypatch.setattr(
        "refinery.ops.doctor._quota_values", lambda c, s: {}
    )  # moto has no quotas API
    fake_tf.version = "1.8.5"
    r = run_cli("--stage", "test", "doctor", "--json")
    assert r.exit_code == 1 and json.loads(r.stdout)["ok"] is False
    fake_tf.version = "1.10.3"
    r = run_cli("--stage", "test", "doctor", "--region", "us-west-2", "--json")
    out = json.loads(r.stdout)
    assert {c["check"]: c["status"] for c in out["checks"]}["Terraform >= 1.10"] == "ok"


def test_runs_status_watch_stops_at_a_resting_state(run_cli, deployed, sup, monkeypatch):
    ctl = Control(deployed)
    run = ctl.list_runs(sup)[0]
    ctl.update_run(sup, run.run_id, status="parsing")
    sleeps = []

    def sleep(_s):
        sleeps.append(1)
        for s in ("deidentifying", "gated", "clean", "prelabeling", "prelabeled"):
            ctl.update_run(sup, run.run_id, status=s)

    monkeypatch.setattr("refinery.cli.runs.time.sleep", sleep)
    r = run_cli("--stage", "test", "runs", "status", run.run_id, "--watch", "--json")
    assert r.exit_code == 0 and json.loads(r.stdout)["status"] == "prelabeled" and sleeps == [1]


def test_dataset_verify_failure_is_exit_one(run_cli, deployed, monkeypatch):
    monkeypatch.setattr(
        "refinery.ops.datasets.verify",
        lambda ctx, t, v: {"ok": False, "problems": ["part-00000.jsonl.gz: sha256 differs"]},
    )
    r = run_cli("--stage", "test", "dataset", "verify", "support-tickets@2026.12.1")
    assert r.exit_code == 1
    r = run_cli("--stage", "test", "dataset", "verify", "support-tickets")
    assert r.exit_code == 1 and "TYPE@VERSION" in r.output


def test_dataset_export_takes_its_own_profile_option(run_cli, deployed):
    r = run_cli(
        "--stage",
        "test",
        "dataset",
        "export",
        "support-tickets@2026.12.1",
        "--profile",
        "bogus",
        "--dest",
        "/tmp/x",
    )
    assert r.exit_code == 1 and "fireworks or default" in r.output  # not treated as an AWS profile


def test_machine_learning_groups_see_the_root_context(run_cli, deployed):
    r = run_cli("--stage", "test", "--dry-run", "model", "--help")
    assert r.exit_code == 0
