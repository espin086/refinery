locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"
  table_arn  = "arn:aws:dynamodb:${var.region}:${local.account_id}:table/${var.table}"

  bucket_arns = { for z, n in var.buckets : z => "arn:aws:s3:::${n}" }

  public_workteam_arn = var.public_workteam_arn != null ? var.public_workteam_arn : "arn:aws:sagemaker:${var.region}:394669845002:workteam/public-crowd/default"
}
