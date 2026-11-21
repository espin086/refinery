output "stage" {
  value = var.stage
}

output "account_id" {
  value = local.account_id
}

output "region" {
  value = var.region
}

output "table" {
  value = aws_dynamodb_table.control.name
}

output "buckets" {
  value = { for z in local.zones : z => local.bucket_names[z] }
  depends_on = [
    module.bucket_quarantine, module.bucket_clean, module.bucket_labeled,
    module.bucket_datasets, module.bucket_artifacts,
  ]
}

output "platform_kms_key_arn" {
  value = aws_kms_key.platform.arn
}

output "data_role_arn" {
  value = aws_iam_role.data.arn
}
