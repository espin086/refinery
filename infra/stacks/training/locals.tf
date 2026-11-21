locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"
  table_arn  = "arn:aws:dynamodb:${var.region}:${local.account_id}:table/${var.table}"

  bucket_arns = { for z, n in var.buckets : z => "arn:aws:s3:::${n}" }

  training_image_uri = var.training_image_uri != null ? var.training_image_uri : "${lookup(var.dlc_account, var.region, "763104351884")}.dkr.ecr.${var.region}.amazonaws.com/pytorch-training:${var.training_image_tag}"
}
