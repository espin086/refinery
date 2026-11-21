locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"

  # Glue names allow no hyphen. Must equal refinery.core.analytics.database_name(stage).
  database  = "refinery_${replace(var.stage, "-", "_")}"
  workgroup = local.prefix

  # One schema file shared with the package (tests compare it with the rows the CLI writes).
  tables = jsondecode(file("${path.module}/tables.json"))

  results_prefix   = "athena-results/"
  results_location = "s3://${var.buckets["artifacts"]}/${local.results_prefix}"
  bucket_arn       = { for z, n in var.buckets : z => "arn:aws:s3:::${n}" }

  catalog_arn  = "arn:aws:glue:${var.region}:${local.account_id}:catalog"
  database_arn = "arn:aws:glue:${var.region}:${local.account_id}:database/${local.database}"
  tables_arn   = "arn:aws:glue:${var.region}:${local.account_id}:table/${local.database}/*"

  # Saved queries: the dashboard panels. SQL lives in queries/<name>.sql.
  queries = {
    "pipeline-status"        = "Runs, records and characters by status."
    "runs-needing-attention" = "Runs that are held, failed, without a grant or failed integrity."
    "supplier-activity"      = "Per supplier: runs, records, last run and active grants."
    "ledger-volume"          = "Judgments by supplier, run, source and tier, with first and last time."
    "label-agreement"        = "How often human verification agrees with the model, by run and tier."
    "labeling-jobs"          = "Labeling jobs by tier and status."
    "dataset-versions"       = "Published versions with records, size, recall and label tier."
    "dataset-label-mix"      = "Label distribution inside each published version."
    "dataset-lineage"        = "Datasets, ledger and runs in one statement: where each version's records came from."
    "audit-trail-7d"         = "Audit events of the last seven days, newest first."
    "training-runs"          = "Training runs with instance, Spot use and billable seconds."
    "catalog-freshness"      = "When the control snapshot was last refreshed."
  }
}
