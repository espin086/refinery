output "training_role_arn" {
  value = aws_iam_role.training.arn
}

output "training_image_uri" {
  value = local.training_image_uri
}

output "reaper_function_name" {
  value = module.reaper.name
}
