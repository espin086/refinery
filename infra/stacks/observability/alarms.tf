# Notice-level alarms, ADR 0012. Kept well under 20. An empty target variable skips the alarm.
# Alarm names carry no stage-wide wildcard so each destroys with this stack.

resource "aws_cloudwatch_metric_alarm" "pipeline_failed" {
  count               = local.has_state_machine ? 1 : 0
  alarm_name          = "${local.prefix}-pipeline-executions-failed"
  namespace           = "AWS/States"
  metric_name         = "ExecutionsFailed"
  dimensions          = { StateMachineArn = var.state_machine_arn }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.notice.arn]
}

resource "aws_cloudwatch_metric_alarm" "intake_dlq" {
  count               = local.has_dlq ? 1 : 0
  alarm_name          = "${local.prefix}-intake-dlq-not-empty"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = var.intake_dlq_name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.notice.arn]
}

resource "aws_cloudwatch_metric_alarm" "lambda_errors" {
  for_each            = toset(var.alarm_function_names)
  alarm_name          = "${each.value}-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = each.value }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.notice.arn]
}

resource "aws_cloudwatch_metric_alarm" "lambda_concurrency" {
  alarm_name          = "${local.prefix}-lambda-concurrency-high"
  namespace           = "AWS/Lambda"
  metric_name         = "ConcurrentExecutions"
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 800
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.notice.arn]
}

# CloudTrail is deliberately not created: the first trail is free but data events and
# long retention are billed per event, and the audit trail the product needs lives in the
# control table (AUDIT# items). Revisit when a customer requires account-level audit.

resource "aws_cloudwatch_event_rule" "pipeline_failed" {
  count       = local.has_state_machine ? 1 : 0
  name        = "${local.prefix}-pipeline-execution-failed"
  description = "Pipeline execution failed or timed out"
  event_pattern = jsonencode({
    source        = ["aws.states"]
    "detail-type" = ["Step Functions Execution Status Change"]
    detail = {
      status          = ["FAILED", "TIMED_OUT"]
      stateMachineArn = [var.state_machine_arn]
    }
  })
}

resource "aws_cloudwatch_event_target" "pipeline_failed" {
  count = local.has_state_machine ? 1 : 0
  rule  = aws_cloudwatch_event_rule.pipeline_failed[0].name
  arn   = aws_sns_topic.notice.arn
}

resource "aws_cloudwatch_event_rule" "training_stopped" {
  name        = "${local.prefix}-training-job-stopped"
  description = "SageMaker training job stopped or failed"
  event_pattern = jsonencode({
    source        = ["aws.sagemaker"]
    "detail-type" = ["SageMaker Training Job State Change"]
    detail = {
      TrainingJobStatus = ["Stopped", "Failed"]
      TrainingJobName   = [{ prefix = "refinery-" }]
    }
  })
}

resource "aws_cloudwatch_event_target" "training_stopped" {
  rule = aws_cloudwatch_event_rule.training_stopped.name
  arn  = aws_sns_topic.notice.arn
}
