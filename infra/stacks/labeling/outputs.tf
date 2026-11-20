output "private_workteam_arn" {
  value = aws_sagemaker_workteam.private.arn
}

output "labeling_portal_url" {
  value = "https://${aws_sagemaker_workforce.private.subdomain}"
}

output "public_workteam_arn" {
  value = local.public_workteam_arn
}

output "labeling_role_arn" {
  value = aws_iam_role.labeling.arn
}

output "gt_pre_lambda_arn" {
  value = module.fn["gt-pre"].arn
}

output "gt_post_lambda_arn" {
  value = module.fn["gt-post"].arn
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.labelers.id
}
