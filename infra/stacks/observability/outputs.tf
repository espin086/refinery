output "sns_urgent_arn" {
  value = aws_sns_topic.urgent.arn
}

output "sns_notice_arn" {
  value = aws_sns_topic.notice.arn
}

output "dashboard_name" {
  value = aws_cloudwatch_dashboard.main.dashboard_name
}

output "budget_name" {
  value = aws_budgets_budget.monthly.name
}
