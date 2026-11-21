# Upload manifest -> EventBridge -> intake queue -> start-run Lambda.

resource "aws_sqs_queue" "intake_dlq" {
  name                      = "${local.prefix}-intake-dlq"
  sqs_managed_sse_enabled   = true
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "intake" {
  name                       = "${local.prefix}-intake"
  sqs_managed_sse_enabled    = true
  visibility_timeout_seconds = 360 # six times the start-run timeout
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.intake_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "aws_cloudwatch_event_rule" "manifest_uploaded" {
  name        = "${local.prefix}-manifest-uploaded"
  description = "Supplier upload manifest written to quarantine"
  event_pattern = jsonencode({
    source        = ["aws.s3"]
    "detail-type" = ["Object Created"]
    detail = {
      bucket = { name = [var.buckets["quarantine"]] }
      object = { key = [{ suffix = "/upload/manifest.json" }] }
    }
  })
}

resource "aws_cloudwatch_event_target" "manifest_to_queue" {
  rule = aws_cloudwatch_event_rule.manifest_uploaded.name
  arn  = aws_sqs_queue.intake.arn
}

data "aws_iam_policy_document" "intake_queue" {
  statement {
    sid       = "AllowEventBridge"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.intake.arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.manifest_uploaded.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "intake" {
  queue_url = aws_sqs_queue.intake.id
  policy    = data.aws_iam_policy_document.intake_queue.json
}
