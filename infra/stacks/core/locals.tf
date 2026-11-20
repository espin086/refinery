locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"
  zones      = ["quarantine", "clean", "labeled", "datasets", "artifacts"]

  bucket_names = { for z in local.zones : z => "refinery-${var.stage}-${z}-${local.account_id}-${var.region}" }
  bucket_arns  = { for z, n in local.bucket_names : z => "arn:aws:s3:::${n}" }

  table_name     = "${local.prefix}-control"
  table_arn      = "arn:aws:dynamodb:${var.region}:${local.account_id}:table/${local.table_name}"
  data_role_name = "${local.prefix}-data"
}
