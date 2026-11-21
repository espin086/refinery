# ruff: noqa: E501, RUF059, S105
"""Secrets, suppliers, grants, sourcing, buyers, stage protection, login and doctor."""

import hashlib
import json
from datetime import date

import boto3
import pytest

from refinery.aws.control import Control
from refinery.aws.storage import Storage
from refinery.cli.safety import Refused
from refinery.config import Settings
from refinery.core.keys import Zone
from refinery.ops import auth, buyers, doctor, grants, sourcing, stage, suppliers
from refinery.ops import secrets as ops_secrets
from refinery.ops import terraform as tf
from tests.aws import helpers as h
from tests.ops import helpers as oh

SECRET = "sk-test-9f8e7d6c5b4a-never-print-me"


@pytest.fixture
def kctx(env, tmp_path, monkeypatch):
    """A Context whose settings carry a real (moto) platform key; prompts are non-interactive."""
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    key = boto3.client("kms", region_name=oh.REGION).create_key()["KeyMetadata"]["Arn"]
    settings = Settings(**{**env.__dict__, "extra": {"platform_kms_key_arn": key}})
    return oh.make_ctx(tmp_path, settings)


# -- secrets ----------------------------------------------------------------------------------
def test_secret_roundtrip_is_securestring_under_the_platform_key(kctx):
    res = ops_secrets.set_secret(kctx, "gemini_api_key", SECRET)
    assert res == {"name": "gemini_api_key", "stored": True, "replaced": False}
    assert SECRET not in json.dumps(res)
    ssm = boto3.client("ssm", region_name=oh.REGION)
    p = ssm.describe_parameters()["Parameters"][0]
    assert p["Name"] == "/refinery/test/secrets/gemini_api_key" and p["Type"] == "SecureString"
    assert p["KeyId"] == kctx.settings.extra["platform_kms_key_arn"]
    assert ops_secrets.get_secret(kctx, "gemini_api_key") == SECRET
    listed = ops_secrets.list_secrets(kctx)
    assert [r["name"] for r in listed["secrets"]] == ["gemini_api_key"]
    assert SECRET not in json.dumps(listed, default=str)


def test_replacing_a_secret_asks_first(kctx, monkeypatch):
    ops_secrets.set_secret(kctx, "gemini_api_key", SECRET)
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    kctx.assume_yes = False
    with pytest.raises(Refused):
        ops_secrets.set_secret(kctx, "gemini_api_key", "new-value")
    assert ops_secrets.get_secret(kctx, "gemini_api_key") == SECRET
    kctx.assume_yes = True
    res = ops_secrets.set_secret(kctx, "gemini_api_key", "new-value")
    assert res["replaced"] is True
    assert ops_secrets.get_secret(kctx, "gemini_api_key") == "new-value"


def test_secret_falls_back_to_the_environment_then_fails_clearly(kctx, monkeypatch):
    with pytest.raises(ops_secrets.SecretMissingError, match="REFINERY_FIREWORKS_API_KEY"):
        ops_secrets.get_secret(kctx, "fireworks_api_key")
    monkeypatch.setenv("REFINERY_FIREWORKS_API_KEY", "from-env")
    assert ops_secrets.get_secret(kctx, "fireworks_api_key") == "from-env"


def test_secret_names_and_values_are_validated(kctx):
    for bad in ("Gemini", "a", "../x", "has space"):
        with pytest.raises(Refused):
            ops_secrets.parameter_name(kctx, bad)
    with pytest.raises(Refused, match="empty"):
        ops_secrets.set_secret(kctx, "gemini_api_key", "")


def test_secret_delete_is_class_one(kctx):
    ops_secrets.set_secret(kctx, "gemini_api_key", SECRET)
    with pytest.raises(Refused, match="needs confirmation"):
        ops_secrets.delete_secret(kctx, "gemini_api_key")
    kctx.dry_run = True
    assert ops_secrets.delete_secret(kctx, "gemini_api_key")["dry_run"]
    assert ops_secrets.list_secrets(kctx)["secrets"]
    kctx.dry_run, kctx.assume_yes = False, True
    assert ops_secrets.delete_secret(kctx, "gemini_api_key")["deleted"]
    assert not ops_secrets.list_secrets(kctx)["secrets"]
    with pytest.raises(Refused, match="does not exist"):
        ops_secrets.delete_secret(kctx, "gemini_api_key")


# -- suppliers --------------------------------------------------------------------------------
def test_add_supplier_creates_key_secret_and_profile(ctx, env):
    res = suppliers.add_supplier(ctx, "Acme", {"industry": "retail"})
    sid = res["supplier_id"]
    sup = Control(env).get_supplier(sid)
    assert sup["name"] == "Acme" and sup["profile"] == {"industry": "retail"}
    assert sup["kms_key_arn"] == res["kms_key_arn"] and sup["secret_ct"]
    kms = boto3.client("kms", region_name=oh.REGION)
    assert (
        kms.describe_key(KeyId=f"alias/refinery-test-{sid}")["KeyMetadata"]["KeyState"] == "Enabled"
    )
    tags = {
        t["TagKey"]: t["TagValue"] for t in kms.list_resource_tags(KeyId=sup["kms_key_arn"])["Tags"]
    }
    assert tags["refinery:supplier_id"] == sid
    assert [a["action"] for a in Control(env).list_audit(sid)] == ["supplier-added"]
    assert suppliers.list_suppliers(ctx)["suppliers"][0]["status"] == "active"
    with pytest.raises(Refused):
        suppliers.add_supplier(ctx, "  ")


def test_add_supplier_dry_run_creates_nothing(ctx, env):
    ctx.dry_run = True
    assert suppliers.add_supplier(ctx, "Acme")["dry_run"]
    assert Control(env).list_suppliers() == []


@pytest.fixture
def supplier(ctx, env):
    sid = suppliers.add_supplier(ctx, "Acme")["supplier_id"]
    ctl = Control(env)
    g = h.add_grant(ctl, sid)
    run = h.add_run(ctl, sid)
    st = Storage(env)
    for zone in (Zone.CLEAN, Zone.LABELED, Zone.ARTIFACTS, Zone.QUARANTINE):
        st.put_bytes(zone, f"{sid}/{run.run_id}/x.bin", b"12345")
    st.put_bytes(Zone.CLEAN, "sup_OTHER0000000000000000000A/run/x.bin", b"keep")
    # a published version and a model card that name this supplier
    st.put_json(Zone.DATASETS, "support-tickets/2026.12.1/lineage.json",
                {"shards": [{"name": "part-00000.jsonl.gz", "suppliers": [sid], "grants": [], "runs": []}]})  # fmt: skip
    st.put_json(Zone.DATASETS, "support-tickets/2026.12.2/lineage.json",
                {"shards": [{"name": "p", "suppliers": ["sup_OTHER0000000000000000000A"]}]})  # fmt: skip
    st.put_bytes(Zone.ARTIFACTS, "runs/trn_1/model_card.md", f"trained on {sid}".encode())
    st.put_bytes(Zone.ARTIFACTS, "runs/trn_2/model_card.md", b"trained on another")
    return sid, g, run


def test_remove_supplier_refuses_without_the_right_confirmations(ctx, env, supplier):
    sid, _g, run = supplier
    with pytest.raises(Refused, match="typed confirmation"):
        suppliers.remove_supplier(ctx, sid)
    ctx.assume_yes = True
    with pytest.raises(Refused, match="--yes is not enough"):
        suppliers.remove_supplier(ctx, sid)
    ctx.assume_yes = False
    with pytest.raises(Refused, match="does not match the stage"):
        suppliers.remove_supplier(ctx, sid, confirm="prod", confirm_supplier=sid)
    with pytest.raises(Refused, match="supplier id"):
        suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier="sup_wrong")
    ctx.stage_settings.protected = True
    with pytest.raises(Refused, match="protected"):
        suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier=sid)
    ctx.stage_settings.protected = False
    ctx.stage_settings.account_id = "999999999999"
    with pytest.raises(Refused, match="wrong AWS account"):
        suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier=sid)
    # nothing happened
    assert Storage(env).list_keys(Zone.CLEAN, f"{sid}/")
    key = Control(env).get_supplier(sid)["kms_key_arn"]
    assert boto3.client("kms", region_name=oh.REGION).describe_key(KeyId=key)["KeyMetadata"][
        "Enabled"
    ]
    assert not (ctx.config_dir / "backups").exists()


def test_remove_supplier_dry_run_changes_nothing(ctx, env, supplier):
    sid, _g, _run = supplier
    ctx.dry_run = True
    assert suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier=sid)["dry_run"]
    assert Storage(env).list_keys(Zone.CLEAN, f"{sid}/")
    assert not (ctx.config_dir / "backups").exists()


def test_remove_then_restore_supplier(ctx, env, supplier):
    sid, g, run = supplier
    res = suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier=sid)
    ctl, st = Control(env), Storage(env)
    sup = ctl.get_supplier(sid)
    kms = boto3.client("kms", region_name=oh.REGION)
    desc = kms.describe_key(KeyId=sup["kms_key_arn"])["KeyMetadata"]
    assert desc["KeyState"] == "PendingDeletion" and not desc["Enabled"]
    assert res["key_deletion_date"] == sup["removal"]["key_deletion_date"]
    # cleaned, labeled and artifact data deleted; the quarantine copy stays (unreadable)
    for zone in (Zone.CLEAN, Zone.LABELED, Zone.ARTIFACTS):
        assert st.list_keys(zone, f"{sid}/") == [] or zone is Zone.CLEAN
    assert (
        st.list_keys(Zone.LABELED, f"{sid}/") == []
        and st.list_keys(Zone.ARTIFACTS, f"{sid}/") == []
    )
    assert st.list_keys(Zone.CLEAN, f"{sid}/") == []
    assert st.list_keys(Zone.CLEAN, "sup_OTHER0000000000000000000A/")  # another supplier untouched
    assert st.list_keys(Zone.QUARANTINE, f"{sid}/")
    assert res["affected_versions"] == ["support-tickets@2026.12.1"]
    assert res["affected_models"] == ["trn_1"]
    assert all(gr.revoked for gr in ctl.list_grants(sid))
    assert "supplier-removed" in [a["action"] for a in ctl.list_audit(sid)]
    # backup written before the deletion, and it holds this supplier's items
    import gzip

    with gzip.open(res["backup"], "rt") as f:
        assert any(g.grant_id in line for line in f)
    assert suppliers.list_suppliers(ctx)["suppliers"][0]["status"].startswith("removed")
    with pytest.raises(Refused, match="already removed"):
        suppliers.remove_supplier(ctx, sid, confirm="test", confirm_supplier=sid)
    with pytest.raises(Refused, match="was removed"):
        from refinery.ops import intake

        intake.create_intake(ctx, sid, "support-tickets")

    out = suppliers.restore_supplier(ctx, sid)
    assert out["restored"]
    assert kms.describe_key(KeyId=sup["kms_key_arn"])["KeyMetadata"]["KeyState"] == "Enabled"
    assert not any(gr.revoked for gr in ctl.list_grants(sid))
    assert "removal" not in ctl.get_supplier(sid)
    with pytest.raises(Refused, match="was not removed"):
        suppliers.restore_supplier(ctx, sid)


# -- grants and sourcing ----------------------------------------------------------------------
def test_grant_add_records_the_agreement_hash_and_validates(ctx, env, tmp_path):
    sid = suppliers.add_supplier(ctx, "Acme")["supplier_id"]
    agreement = tmp_path / "agreement.txt"
    agreement.write_text("we agree")
    res = grants.add_grant(
        ctx, sid, ["training"], agreement, tiers=("private", "public"), pooling=True
    )
    g = Control(env).list_grants(sid)[0]
    assert g.grant_id == res["grant_id"]
    assert g.agreement_sha256 == hashlib.sha256(b"we agree").hexdigest() == res["agreement_sha256"]
    assert g.labeling_tiers == ["private", "public"] and g.pooling is True
    assert isinstance(g.starts, date) and g.ends is None and g.uses == ["training"]
    with pytest.raises(Refused, match="unknown labeling tier"):
        grants.add_grant(ctx, sid, ["training"], agreement, tiers=("moon",))
    with pytest.raises(Refused, match="not found"):
        grants.add_grant(ctx, sid, ["training"], tmp_path / "missing.txt")
    with pytest.raises(Refused, match="at least one"):
        grants.add_grant(ctx, sid, [], agreement)
    with pytest.raises(Refused, match="unknown supplier"):
        grants.add_grant(ctx, "sup_00000000000000000000000000", ["training"], agreement)
    with pytest.raises(Refused, match="before"):
        grants.add_grant(
            ctx, sid, ["training"], agreement, starts=date(2026, 5, 1), ends=date(2026, 1, 1)
        )
    rows = grants.list_grants(ctx)["grants"]
    assert len(rows) == 1 and rows[0]["tiers"] == "private,public"


def test_grant_revoke_is_class_one(ctx, env, tmp_path, monkeypatch):
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    sid = suppliers.add_supplier(ctx, "Acme")["supplier_id"]
    f = tmp_path / "a.txt"
    f.write_text("x")
    gid = grants.add_grant(ctx, sid, ["training"], f)["grant_id"]
    with pytest.raises(Refused, match="needs confirmation"):
        grants.revoke_grant(ctx, gid)
    assert not Control(env).list_grants(sid)[0].revoked
    ctx.dry_run = True
    assert grants.revoke_grant(ctx, gid)["dry_run"]
    assert not Control(env).list_grants(sid)[0].revoked
    ctx.dry_run, ctx.assume_yes = False, True
    assert grants.revoke_grant(ctx, gid)["revoked"]
    assert Control(env).list_grants(sid)[0].revoked
    with pytest.raises(Refused, match="unknown grant"):
        grants.revoke_grant(ctx, "grt_nope")


def test_sourcing_show_and_set(ctx, env):
    sid = suppliers.add_supplier(ctx, "Acme")["supplier_id"]
    assert sourcing.show(ctx, sid)["workforce"] == "auto"
    out = sourcing.set_sourcing(ctx, sid, workforce="private", rule="cheapest")
    assert (
        out["workforce"] == "private"
        and out["rule"] == "cheapest"
        and out["redaction_site"] == "internal"
    )
    for kw in ({"workforce": "robots"}, {"rule": "random"}, {}):
        with pytest.raises(Refused):
            sourcing.set_sourcing(ctx, sid, **kw)


# -- buyers -----------------------------------------------------------------------------------
def test_buyer_and_license(ctx, env):
    bid = buyers.add_buyer(ctx, "PoC Buyer")["buyer_id"]
    assert bid.startswith("buy_")
    res = buyers.add_license(ctx, bid, "support-tickets")
    assert res["versions"] == "*"
    lic = Control(env).get_license(bid, "support-tickets")
    assert lic["versions"] == "*" and lic["uses"] == ["training"]
    buyers.add_license(ctx, bid, "support-tickets", "2026.12.1, 2026.12.2")
    assert Control(env).get_license(bid, "support-tickets")["versions"] == [
        "2026.12.1",
        "2026.12.2",
    ]
    with pytest.raises(Refused, match="invalid version"):
        buyers.add_license(ctx, bid, "support-tickets", "2026.12.0")
    with pytest.raises(Refused, match="unknown buyer"):
        buyers.add_license(ctx, "buy_nope", "support-tickets")
    with pytest.raises(Refused, match="unknown dataset type"):
        buyers.add_license(ctx, bid, "nope")


# -- stage protection -------------------------------------------------------------------------
def test_protect_and_unprotect(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr("refinery.ops._guard.interactive", lambda: False)
    assert stage.protect(ctx)["protected"]
    saved = json.loads((tmp_path / "test.settings.json").read_text())
    assert saved["protected"] is True
    with pytest.raises(Refused, match="typed confirmation"):
        stage.unprotect(ctx)
    ctx.assume_yes = True
    with pytest.raises(Refused, match="--yes is not enough"):
        stage.unprotect(ctx)
    with pytest.raises(Refused, match="does not match"):
        stage.unprotect(ctx, confirm="prod")
    assert ctx.stage_settings.protected
    assert stage.unprotect(ctx, confirm="test")["protected"] is False
    assert json.loads((tmp_path / "test.settings.json").read_text())["protected"] is False


def test_env_create_and_delete(env, tmp_path, fake_tf, monkeypatch):
    base = oh.make_ctx(
        tmp_path, None, assume_yes=True, alert_email="a@b.test", prelabel_model_id="m"
    )
    fake_tf.stage = "scratch"
    res = stage.env_create(base, "scratch")
    assert res["stage"] == "scratch" and len(res["components"]) == 6
    assert (tmp_path / "scratch.settings.json").exists() and (tmp_path / "scratch.json").exists()
    with pytest.raises(Refused, match="already exists"):
        stage.env_create(base, "scratch")
    with pytest.raises(Refused):
        stage.env_create(base, "Bad Name!")
    # delete is class 2: typed stage name, and --yes alone is refused
    with pytest.raises(Refused, match="--yes is not enough"):
        stage.env_delete(base, "scratch")
    out = stage.env_delete(base, "scratch", confirm="scratch")
    assert out["destroyed"][-1] == "core"


# -- login, whoami, doctor --------------------------------------------------------------------
def test_profile_uses_sso(tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text(
        "[profile sso-one]\nsso_session = x\nregion = us-west-2\n[profile keys]\nregion = us-west-2\n"
    )
    assert auth.profile_uses_sso("sso-one", cfg) and not auth.profile_uses_sso("keys", cfg)
    assert not auth.profile_uses_sso("missing", cfg) and not auth.profile_uses_sso(
        "x", tmp_path / "no"
    )


def test_login_runs_aws_sso_login_for_sso_profiles(env, tmp_path, fake_tf, monkeypatch):
    monkeypatch.setattr(auth, "profile_uses_sso", lambda p, path=None: p == "poc-sso")
    c = oh.make_ctx(tmp_path, None, profile="poc-sso")
    res = auth.login(c)
    assert res["sso"] and res["account"] == oh.ACCOUNT
    assert ["aws", "sso", "login", "--profile", "poc-sso"] in fake_tf.calls
    fake_tf.calls.clear()
    plain = oh.make_ctx(tmp_path, None)
    assert auth.login(plain)["sso"] is False and fake_tf.calls == []


def test_whoami_reports_profile_account_stage_and_components(env, tmp_path, fake_tf):
    fake_tf.mark_up("core", "ingestion")
    c = oh.make_ctx(tmp_path, None, profile="refinery-poc")
    who = auth.whoami(c)
    assert (
        who["profile"] == "refinery-poc" and who["account"] == oh.ACCOUNT and who["stage"] == "test"
    )
    assert who["components_up"] == ["core", "ingestion"] and who["logged_in"]


def test_doctor_reports_ok_missing_and_to_confirm(ctx, fake_tf, monkeypatch):
    monkeypatch.setattr(
        doctor, "_quota_values",
        lambda c, svc: {"ml.g5.2xlarge for spot training job usage": 0.0,
                        "ml.g5.2xlarge for training job usage": 1.0} if svc == "sagemaker" else {},
    )  # fmt: skip
    res = doctor.run(ctx)
    by = {c["check"]: c for c in res["checks"]}
    assert by["Terraform >= 1.10"]["status"] == "ok" and by["AWS CLI v2"]["status"] == "ok"
    assert by["AWS identity"]["status"] == "ok" and by["Python >= 3.12"]["status"] == "ok"
    assert by["Bedrock access"]["status"] == "to confirm"  # no model given
    assert by["Quota: ml.g5.2xlarge for spot training job usage"]["status"] == "missing"
    assert by["Quota: ml.g5.2xlarge for training job usage"]["status"] == "ok"
    assert by["Quota: Concurrent executions"]["status"] == "to confirm"  # not found by name
    assert by["Secret: gemini_api_key"]["status"] == "to confirm"
    assert res["ok"] is False
    fake_tf.version, fake_tf.aws_version = "1.8.5", "aws-cli/1.32.0 Python/3.9"
    res = doctor.run(ctx)
    by = {c["check"]: c for c in res["checks"]}
    assert (
        by["Terraform >= 1.10"]["status"] == "missing" and by["AWS CLI v2"]["status"] == "missing"
    )


def test_doctor_bedrock_one_token_call(ctx, fake_tf, monkeypatch):
    seen = {}

    class Fake:
        def converse(self, **kw):
            seen.update(kw)
            return {}

    real = ctx.session.client
    monkeypatch.setattr(
        ctx.session,
        "client",
        lambda name, **k: Fake() if name == "bedrock-runtime" else real(name, **k),
    )
    monkeypatch.setattr(doctor, "_quota_values", lambda c, s: {})
    res = doctor.run(ctx, prelabel_model="us.anthropic.model")
    by = {c["check"]: c for c in res["checks"]}
    assert by["Bedrock access"]["status"] == "ok"
    assert seen["modelId"] == "us.anthropic.model" and seen["inferenceConfig"]["maxTokens"] == 1


def test_terraform_helpers(tmp_path):
    s = tf.summarize_plan({"resource_changes": [
        {"type": "a", "change": {"actions": ["create"]}},
        {"type": "b", "change": {"actions": ["delete", "create"]}},
        {"type": "c", "change": {"actions": ["update"]}},
        {"type": "d", "change": {"actions": ["no-op"]}},
        {"type": "e", "change": {"actions": ["delete"]}},
    ]})  # fmt: skip
    assert (s["add"], s["change"], s["destroy"]) == (2, 1, 2)
    assert s["destroy_types"] == {"b": 1, "e": 1}
    assert tf.state_key("poc", "core") == "refinery/poc/core.tfstate"
    assert tf.state_bucket("1", "us-west-2") == "refinery-tfstate-1-us-west-2"
    assert tf.REPO_ROOT.joinpath("scripts", "build_lambda.py").exists()
