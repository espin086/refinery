resource "aws_sns_topic" "urgent" {
  name = "${local.prefix}-urgent"
}

resource "aws_sns_topic" "notice" {
  name = "${local.prefix}-notice"
}

resource "aws_sns_topic_subscription" "urgent_email" {
  topic_arn = aws_sns_topic.urgent.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_subscription" "notice_email" {
  topic_arn = aws_sns_topic.notice.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

data "aws_iam_policy_document" "urgent" {
  statement {
    sid       = "AllowBudgets"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.urgent.arn]
    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

data "aws_iam_policy_document" "notice" {
  statement {
    sid       = "AllowEventBridgeAndAlarms"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.notice.arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com", "cloudwatch.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_sns_topic_policy" "urgent" {
  arn    = aws_sns_topic.urgent.arn
  policy = data.aws_iam_policy_document.urgent.json
}

resource "aws_sns_topic_policy" "notice" {
  arn    = aws_sns_topic.notice.arn
  policy = data.aws_iam_policy_document.notice.json
}
