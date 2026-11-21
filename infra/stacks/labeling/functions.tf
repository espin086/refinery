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

data "aws_iam_policy_document" "gt_post" {
  statement {
    # Reviewed exception: Ground Truth writes worker output under <sup>/<run>/gt/ and the
    # post-annotation function consolidates it. Read only, labeled bucket, gt prefix only.
    sid       = "ReadGroundTruthOutput"
    actions   = ["s3:GetObject"]
    resources = ["${local.bucket_arns["labeled"]}/*/*/gt/*"]
  }
  statement {
    sid       = "PlatformKeyViaS3"
    actions   = ["kms:Decrypt"]
    resources = [var.platform_kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.${var.region}.amazonaws.com"]
    }
  }
}

module "fn" {
  for_each = {
    "gt-pre"  = { memory = 256, timeout = 30 }
    "gt-post" = { memory = 512, timeout = 60 }
  }
  source = "../../modules/stage_function"

  function_name        = "${local.prefix}-${each.key}"
  handler              = "refinery.handlers.${replace(each.key, "-", "_")}.handler"
  zip_path             = var.lambda_zip_path
  memory_size          = each.value.memory
  timeout              = each.value.timeout
  region               = var.region
  table_arn            = local.table_arn
  data_role_arn        = var.data_role_arn
  platform_kms_key_arn = var.platform_kms_key_arn
  attach_extra_policy  = each.key == "gt-post"
  extra_policy_json    = each.key == "gt-post" ? data.aws_iam_policy_document.gt_post.json : null
  environment          = module.vars.values
}
