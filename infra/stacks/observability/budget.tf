# Whole-account monthly cost. Tag-filtered budgets need the project tag activated as a cost
# allocation tag first, which takes 24 hours and a payer-account action.
resource "aws_budgets_budget" "monthly" {
  name         = local.prefix
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"

  dynamic "notification" {
    for_each = {
      actual_80      = { type = "ACTUAL", threshold = 80 }
      actual_100     = { type = "ACTUAL", threshold = 100 }
      forecasted_80  = { type = "FORECASTED", threshold = 80 }
      forecasted_100 = { type = "FORECASTED", threshold = 100 }
    }
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value.threshold
      threshold_type            = "PERCENTAGE"
      notification_type         = notification.value.type
      subscriber_sns_topic_arns = [aws_sns_topic.urgent.arn]
    }
  }

  depends_on = [aws_sns_topic_policy.urgent]
}
