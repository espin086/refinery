output "analytics_database" {
  value = aws_glue_catalog_database.main.name
}

output "analytics_workgroup" {
  value = aws_athena_workgroup.main.name
}

output "analytics_results_location" {
  value = local.results_location
}

output "analytics_policy_arn" {
  value = aws_iam_policy.analyst.arn
}

output "analytics_role_arn" {
  value = length(aws_iam_role.analyst) > 0 ? aws_iam_role.analyst[0].arn : ""
}

output "analytics_queries" {
  value = sort(keys(local.queries))
}
