"""Static checks over the analytics stack (spec `analytics`, change 0003). No AWS needed."""

from __future__ import annotations

import json
import re

from refinery.core import analytics as core
from refinery.ops import terraform

from .conftest import INFRA, STACKS
from .test_policies import FORBIDDEN, hcl, resource_types

STACK = INFRA / "stacks" / "analytics"
TABLES = json.loads((STACK / "tables.json").read_text())
ALLOWED = {
    "aws_glue_catalog_database", "aws_glue_catalog_table", "aws_athena_workgroup",
    "aws_athena_named_query", "aws_iam_policy", "aws_iam_role", "aws_iam_role_policy_attachment",
}  # fmt: skip


def queries() -> dict[str, str]:
    return {p.stem: p.read_text() for p in sorted((STACK / "queries").glob("*.sql"))}


def tables_in(sql: str) -> set[str]:
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    return set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)\b", body)) & set(TABLES)


def test_stack_order_ends_with_analytics():
    assert tuple(STACKS) == terraform.STACK_ORDER
    assert "analytics" not in terraform.LAMBDA_COMPONENTS  # no code is deployed


def test_scenario_nothing_bills_between_queries():
    """Scenario: Nothing bills between queries (only catalog, workgroup and IAM resources)."""
    types = set(resource_types(hcl("stacks", "analytics")))
    assert types == ALLOWED
    assert not types & set(FORBIDDEN)
    for hourly in ("aws_glue_crawler", "aws_glue_job", "aws_quicksight", "aws_lambda_function"):
        assert hourly not in hcl("stacks", "analytics")


def test_scenario_runaway_query_is_cancelled():
    """Scenario: Runaway query is cancelled (an enforced per-query scan limit)."""
    text = hcl("stacks", "analytics", "athena.tf")
    assert "enforce_workgroup_configuration    = true" in text
    assert "bytes_scanned_cutoff_per_query     = var.scan_limit_mb * 1024 * 1024" in text
    variables = hcl("stacks", "analytics", "variables.tf")
    assert re.search(r'variable "scan_limit_mb" \{[^}]*default\s*=\s*1024', variables)
    assert "var.scan_limit_mb >= 10" in variables  # Athena's own minimum


def test_scenario_quarantine_is_denied_and_text_zones_are_not_granted():
    """Scenarios: Quarantine is denied; Clean zone and labeled records are not granted."""
    text = hcl("stacks", "analytics", "iam.tf")
    deny = re.search(r'sid\s*=\s*"NeverRawText".*?\n  \}', text, flags=re.S)[0]
    assert 'effect    = "Deny"' in deny and '"s3:*"' in deny
    assert deny.count("${local.prefix}-quarantine-*") == 2
    assert '"clean"' not in text and "/final/" not in text
    read = re.search(r'sid\s*=\s*"ReadQueryableObjects".*?\n  \}', text, flags=re.S)[0]
    assert re.findall(r'bucket_arn\["(\w+)"\]\}(\S*)"', read) == [
        ("datasets", "/*"),
        ("labeled", "/*/*/judgments/*"),
        ("labeled", "/*/*/prelabel/*"),
        ("artifacts", "/analytics/*"),
    ]
    writes = re.findall(r'"(s3:(?:Put|Delete)\w+)"', text)
    assert writes == ["s3:PutObject"]  # query results only
    assert "${local.results_prefix}*" in text
    assert not re.search(r'"glue:(Create|Update|Delete|BatchCreate)', text)
    assert 'variable = "kms:ViaService"' in text


def test_results_go_to_the_artifacts_zone_and_expire():
    """Scenario: Results older than 30 days are deleted."""
    assert 'results_prefix   = "athena-results/"' in hcl("stacks", "analytics", "locals.tf")
    assert core.RESULTS_PREFIX == "athena-results/"
    assert 'expire_prefix_days = { "athena-results/" = 30 }' in hcl("stacks", "core", "buckets.tf")
    module = hcl("modules", "zone_bucket")
    assert "for_each = var.expire_prefix_days" in module
    assert "prefix = rule.key" in module


def test_database_name_matches_the_package():
    text = hcl("stacks", "analytics", "locals.tf")
    assert 'database  = "refinery_${replace(var.stage, "-", "_")}"' in text
    assert core.database_name("my-test") == "refinery_my_test"


def test_tables_file_is_the_catalog():
    assert set(TABLES) == {core.LEDGER_TABLE, core.RECORDS_TABLE, *core.SNAPSHOT_TABLES}
    assert "jsondecode(file(" in hcl("stacks", "analytics", "locals.tf")
    for name, t in TABLES.items():
        assert t["zone"] in {"labeled", "datasets", "artifacts"}, name  # never quarantine or clean
        assert all(
            re.fullmatch(r"[a-z][a-z0-9_]*", c[0]) for c in t["columns"] + t["partitions"]
        ), name


def test_every_saved_query_has_sql_and_reads_known_tables():
    declared = set(
        re.findall(
            r'^\s+"([a-z0-9-]+)"\s+=\s+"', hcl("stacks", "analytics", "locals.tf"), flags=re.M
        )
    )
    sql = queries()
    assert declared == set(sql) and len(sql) >= 10
    for name, text in sql.items():
        assert text.startswith("-- "), name
        assert tables_in(text), name
        assert ";" not in text, name  # Athena runs one statement
    used = set().union(*(tables_in(t) for t in sql.values()))
    assert used >= set(TABLES) - {"approvals"}


def test_scenario_one_statement_across_all_three():
    """Scenario: One statement across all three (datasets, the ledger and run history)."""
    assert tables_in(queries()["dataset-lineage"]) >= {"dataset_records", "ledger", "runs"}


def test_saved_queries_use_only_declared_columns():
    """A column typo in a panel would only show up in the console; catch it here."""
    cols = {c[0] for t in TABLES.values() for c in t["columns"] + t["partitions"]}
    for name, text in queries().items():
        for ref in re.findall(r"\b[a-z]\.([a-z_]+)\b", text):
            assert ref in cols | {"label", "record_id", "active_grants"}, (name, ref)
