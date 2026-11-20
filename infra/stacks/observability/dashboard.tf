locals {
  dashboard_widgets = concat(
    local.has_state_machine ? [{
      type = "metric", x = 0, y = 0, width = 12, height = 6
      properties = {
        title  = "Pipeline executions"
        region = var.region
        stat   = "Sum"
        period = 300
        metrics = [
          ["AWS/States", "ExecutionsStarted", "StateMachineArn", var.state_machine_arn],
          [".", "ExecutionsSucceeded", ".", "."],
          [".", "ExecutionsFailed", ".", "."],
        ]
      }
    }] : [],
    local.has_dlq ? [{
      type = "metric", x = 12, y = 0, width = 12, height = 6
      properties = {
        title   = "Intake dead-letter queue"
        region  = var.region
        stat    = "Maximum"
        period  = 300
        metrics = [["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", var.intake_dlq_name]]
      }
    }] : [],
    [{
      type = "metric", x = 0, y = 6, width = 12, height = 6
      properties = {
        title  = "Lambda errors"
        region = var.region
        stat   = "Sum"
        period = 300
        metrics = length(var.alarm_function_names) > 0 ? [
          for f in var.alarm_function_names : ["AWS/Lambda", "Errors", "FunctionName", f]
        ] : [["AWS/Lambda", "Errors"]]
      }
    }],
    [{
      type = "metric", x = 12, y = 6, width = 12, height = 6
      properties = {
        title   = "Lambda concurrent executions (account)"
        region  = var.region
        stat    = "Maximum"
        period  = 60
        metrics = [["AWS/Lambda", "ConcurrentExecutions"]]
      }
    }],
  )
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = local.prefix
  dashboard_body = jsonencode({ widgets = local.dashboard_widgets })
}
