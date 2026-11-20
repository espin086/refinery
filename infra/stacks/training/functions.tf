module "vars" {
  source            = "../../modules/function_env"
  stage             = var.stage
  account_id        = local.account_id
  region            = var.region
  table             = var.table
  buckets           = var.buckets
  data_role_arn     = var.data_role_arn
  ner               = var.ner
  recall_threshold  = var.recall_threshold
  prelabel_model_id = var.prelabel_model_id
  link_broker_url   = var.link_broker_url
}

data "aws_iam_policy_document" "reaper" {
  statement {
    sid       = "ListJobs"
    actions   = ["sagemaker:ListTrainingJobs"]
    resources = ["*"]
  }
  statement {
    sid = "StopOverdueJobs"
    actions = [
      "sagemaker:DescribeTrainingJob", "sagemaker:StopTrainingJob", "sagemaker:ListTags",
    ]
    resources = ["arn:aws:sagemaker:${var.region}:${local.account_id}:training-job/*"]
  }
}

module "reaper" {
  source = "../../modules/stage_function"

  function_name        = "${local.prefix}-reaper"
  handler              = "refinery.handlers.reaper.handler"
  zip_path             = var.lambda_zip_path
  memory_size          = 256
  timeout              = 120
  region               = var.region
  table_arn            = local.table_arn
  data_role_arn        = var.data_role_arn
  platform_kms_key_arn = var.platform_kms_key_arn
  attach_extra_policy  = true
  extra_policy_json    = data.aws_iam_policy_document.reaper.json
  environment          = module.vars.values
}

resource "aws_cloudwatch_event_rule" "reaper" {
  name                = "${local.prefix}-reaper"
  description         = "Stop overdue SageMaker training jobs"
  schedule_expression = "rate(15 minutes)"
}

resource "aws_cloudwatch_event_target" "reaper" {
  rule = aws_cloudwatch_event_rule.reaper.name
  arn  = module.reaper.arn
}

resource "aws_lambda_permission" "reaper" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = module.reaper.name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.reaper.arn
}
