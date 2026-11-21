"""Static policy checks over the HCL text (no AWS, no terraform needed)."""

from __future__ import annotations

import re

import pytest

from .conftest import INFRA, STACKS

FORBIDDEN = [
    "aws_nat_gateway", "aws_lb", "aws_alb", "aws_db_instance", "aws_rds_cluster",
    "aws_opensearch_domain", "aws_elasticsearch_domain", "aws_eks_cluster",
    "aws_sagemaker_endpoint", "aws_sagemaker_notebook_instance", "aws_mq_broker",
    "aws_elasticache_cluster",
]  # fmt: skip

REQUIRED_OUTPUTS = {
    "core": {
        "stage",
        "account_id",
        "region",
        "table",
        "buckets",
        "platform_kms_key_arn",
        "data_role_arn",
    },
    "ingestion": {
        "state_machine_arn", "intake_queue_url", "link_broker_url", "ner", "recall_threshold",
        "prelabel_model_id",
    },
    "labeling": {
        "private_workteam_arn", "labeling_portal_url", "public_workteam_arn", "labeling_role_arn",
        "gt_pre_lambda_arn", "gt_post_lambda_arn", "cognito_user_pool_id",
    },
    "training": {"training_role_arn", "training_image_uri", "reaper_function_name"},
    "observability": {"sns_urgent_arn", "sns_notice_arn", "dashboard_name", "budget_name"},
    "analytics": {
        "analytics_database", "analytics_workgroup", "analytics_results_location",
        "analytics_policy_arn", "analytics_role_arn", "analytics_queries",
    },
}  # fmt: skip


def hcl(*parts) -> str:
    base = INFRA.joinpath(*parts)
    files = [base] if base.is_file() else sorted(base.rglob("*.tf"))
    return "\n".join(f.read_text() for f in files)


def all_tf():
    return sorted(INFRA.rglob("*.tf"))


def resource_types(text: str) -> list[str]:
    return re.findall(r'^resource\s+"(\w+)"', text, flags=re.M)


def test_stack_directories_match_cli_order():
    found = sorted(p.name for p in (INFRA / "stacks").iterdir() if p.is_dir())
    assert found == sorted(STACKS)
    assert not (INFRA / "platform").exists()


@pytest.mark.parametrize("stack", STACKS)
def test_stack_has_partial_s3_backend(stack):
    assert re.search(r'backend\s+"s3"\s*\{\s*\}', hcl("stacks", stack, "versions.tf"))


def test_no_hourly_billed_resources():
    for path in all_tf():
        types = resource_types(path.read_text())
        bad = [t for t in types if t in FORBIDDEN]
        assert not bad, f"{path}: {bad}"
        if "aws_vpc_endpoint" in types:
            assert "Interface" not in path.read_text(), (
                f"{path}: interface VPC endpoint bills hourly"
            )


def test_every_bucket_goes_through_zone_bucket():
    for path in all_tf():
        if "modules/zone_bucket" in str(path) or "bootstrap" in path.parts:
            continue  # the module itself; bootstrap makes the state bucket (local state)
        assert "aws_s3_bucket" not in resource_types(path.read_text()), path
    core = hcl("stacks", "core")
    zones = re.findall(r'module\s+"bucket_(\w+)"', core)
    assert sorted(zones) == ["artifacts", "clean", "datasets", "labeled", "quarantine"]
    assert core.count("../../modules/zone_bucket") == 5
    assert "force_destroy = var.force_destroy" in core


def test_only_core_creates_buckets_or_keys():
    for stack in STACKS:
        if stack == "core":
            continue
        text = hcl("stacks", stack)
        assert "zone_bucket" not in text
        assert "aws_kms_key" not in resource_types(text)
        assert "aws_dynamodb_table" not in resource_types(text)


@pytest.mark.parametrize("stack", STACKS)
def test_required_outputs(stack):
    outputs = set(re.findall(r'^output\s+"(\w+)"', hcl("stacks", stack, "outputs.tf"), flags=re.M))
    missing = REQUIRED_OUTPUTS[stack] - outputs
    assert not missing, f"{stack} missing outputs {missing}"


def test_core_variables_and_stage_region_everywhere():
    for stack in STACKS:
        names = set(
            re.findall(r'^variable\s+"(\w+)"', hcl("stacks", stack, "variables.tf"), flags=re.M)
        )
        assert {"stage", "region"} <= names, stack
    for stack in ["ingestion", "labeling", "training"]:
        names = set(
            re.findall(r'^variable\s+"(\w+)"', hcl("stacks", stack, "variables.tf"), flags=re.M)
        )
        assert {
            "table",
            "buckets",
            "platform_kms_key_arn",
            "data_role_arn",
            "lambda_zip_path",
        } <= names


def test_no_remote_state_lookups():
    assert "terraform_remote_state" not in hcl()


def test_alarm_count_at_most_20():
    text = hcl("stacks", "observability")
    blocks = len(re.findall(r'^resource\s+"aws_cloudwatch_metric_alarm"', text, flags=re.M))
    # lambda_errors is a for_each over alarm_function_names (three functions today)
    assert blocks - 1 + 3 <= 20
    assert "for_each            = toset(var.alarm_function_names)" in text


def test_optional_alarm_targets_tolerate_empty_string():
    text = hcl("stacks", "observability", "variables.tf")
    for var in ["state_machine_arn", "intake_dlq_name"]:
        assert re.search(rf'variable\s+"{var}"\s*\{{[^}}]*default\s*=\s*""', text), var
    alarms = hcl("stacks", "observability", "alarms.tf")
    assert "count               = local.has_state_machine ? 1 : 0" in alarms


def test_execution_roles_have_no_s3_or_quarantine_access():
    module = hcl("modules", "stage_function")
    assert "s3:" not in module
    assert "dynamodb:LeadingKeys" in module
    # Only the data role (core/iam_data.tf) may name the quarantine bucket in a policy.
    for path in all_tf():
        if path.name == "iam_data.tf":
            continue
        text = path.read_text()
        assert 'arns["quarantine"]' not in text, path
    # The lone reviewed s3 read on an execution role: gt-post, labeled bucket, gt prefix.
    gt = hcl("stacks", "labeling", "functions.tf")
    assert re.search(r'"s3:GetObject"', gt)
    assert 'bucket_arns["labeled"]}/*/*/gt/*' in gt
    assert "quarantine" not in gt
    # Ingestion functions carry no S3 actions at all.
    assert "s3:" not in hcl("stacks", "ingestion")


def test_data_role_is_tag_scoped():
    text = hcl("stacks", "core", "iam_data.tf")
    assert "aws:RequestTag/supplier_id" in text
    assert "aws:PrincipalTag/supplier_id" in text
    assert "max_session_duration = 3600" in text


@pytest.mark.parametrize("stack", STACKS)
def test_stack_provider_tags_project_and_stage(stack):
    text = hcl("stacks", stack, "versions.tf")
    assert 'project = "refinery"' in text and "stage   = var.stage" in text
