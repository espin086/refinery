# One workgroup per stage. Athena bills per query by data scanned and nothing between queries.
# The scan limit cancels a query that would read more than var.scan_limit_mb.

resource "aws_athena_workgroup" "main" {
  name          = local.workgroup
  description   = "Refinery ${var.stage} analytics. Per-query scan limit ${var.scan_limit_mb} MB."
  force_destroy = true # saved queries and history go with the stack; data stays in core

  configuration {
    enforce_workgroup_configuration    = true
    publish_cloudwatch_metrics_enabled = true
    bytes_scanned_cutoff_per_query     = var.scan_limit_mb * 1024 * 1024

    engine_version {
      selected_engine_version = "Athena engine version 3"
    }

    result_configuration {
      output_location = local.results_location
      # The artifacts zone is SSE-S3 (it receives access logs, which cannot use KMS).
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

resource "aws_athena_named_query" "panel" {
  for_each = local.queries

  name        = each.key
  description = each.value
  workgroup   = aws_athena_workgroup.main.id
  database    = aws_glue_catalog_database.main.name
  query       = file("${path.module}/queries/${each.key}.sql")
}
