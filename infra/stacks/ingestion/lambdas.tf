locals {
  functions = {
    "start-run"  = { memory = 256, timeout = 60 }
    "parse"      = { memory = 1024, timeout = 300 }
    "deidentify" = { memory = 2048, timeout = 900 }
    "gate"       = { memory = 512, timeout = 60 }
    "prelabel"   = { memory = 1024, timeout = 900 }
    "finalize"   = { memory = 512, timeout = 120 }
  }
}

# Variables for the link broker: it cannot know its own URL (derived from the function).
module "vars_link_broker" {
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
}

module "vars_other" {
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
  link_broker_url   = aws_lambda_function_url.link_broker.function_url
}

data "aws_iam_policy_document" "start_run" {
  statement {
    sid       = "StartPipeline"
    actions   = ["states:StartExecution"]
    resources = [local.state_machine_arn]
  }
  statement {
    sid       = "ReadIntakeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.intake.arn]
  }
}

data "aws_iam_policy_document" "deidentify" {
  statement {
    # Comprehend detection actions do not support resource-level permissions.
    sid       = "DetectPii"
    actions   = ["comprehend:DetectPiiEntities", "comprehend:DetectEntities"]
    resources = ["*"]
  }
}

data "aws_iam_policy_document" "prelabel" {
  statement {
    # The exact ARN form depends on whether var.prelabel_model_id is a foundation model, a
    # system inference profile or an application profile; cross-region profiles route to
    # foundation models in other regions. Scoped to the account for profiles and to Bedrock
    # foundation models for any region. The Converse API is authorised by bedrock:InvokeModel.
    sid     = "InvokeModel"
    actions = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
    resources = [
      "arn:aws:bedrock:*::foundation-model/*",
      "arn:aws:bedrock:*:${local.account_id}:inference-profile/*",
      "arn:aws:bedrock:*:${local.account_id}:application-inference-profile/*",
    ]
  }
}

locals {
  extra_policies = {
    "start-run"  = data.aws_iam_policy_document.start_run.json
    "deidentify" = data.aws_iam_policy_document.deidentify.json
    "prelabel"   = data.aws_iam_policy_document.prelabel.json
  }
}

module "fn" {
  for_each = local.functions
  source   = "../../modules/stage_function"

  function_name        = "${local.prefix}-${each.key}"
  handler              = "refinery.handlers.${replace(each.key, "-", "_")}.handler"
  zip_path             = var.lambda_zip_path
  image_uri            = each.key == "deidentify" && var.deidentify_image_uri != "" ? var.deidentify_image_uri : null
  memory_size          = each.key == "deidentify" && var.deidentify_image_uri != "" ? var.deidentify_memory_mb : each.value.memory
  timeout              = each.value.timeout
  region               = var.region
  table_arn            = local.table_arn
  data_role_arn        = var.data_role_arn
  platform_kms_key_arn = var.platform_kms_key_arn
  attach_extra_policy  = contains(keys(local.extra_policies), each.key)
  extra_policy_json    = lookup(local.extra_policies, each.key, null)
  environment = merge(
    module.vars_other.values,
    { REFINERY_RECALL_GATE = var.recall_gate },
    each.key == "parse" && var.shard_bytes > 0 ? { REFINERY_SHARD_BYTES = tostring(var.shard_bytes) } : {},
    each.key == "deidentify" ? { REFINERY_GLINER_THRESHOLD = tostring(var.gliner_threshold) } : {},
  )
}

module "link_broker" {
  source = "../../modules/stage_function"

  function_name        = "${local.prefix}-link-broker"
  handler              = "refinery.handlers.link_broker.handler"
  zip_path             = var.lambda_zip_path
  memory_size          = 512
  timeout              = 30
  reserved_concurrency = 10
  region               = var.region
  table_arn            = local.table_arn
  data_role_arn        = var.data_role_arn
  platform_kms_key_arn = var.platform_kms_key_arn
  environment          = module.vars_link_broker.values
}

resource "aws_lambda_function_url" "link_broker" {
  function_name      = module.link_broker.name
  authorization_type = "NONE"

  cors {
    allow_origins = ["*"]
    allow_methods = ["GET", "POST", "PUT"]
    allow_headers = ["content-type"]
    max_age       = 86400
  }
}

# Public function URL: what a caller may do is decided by the control table, not by IAM.
resource "aws_lambda_permission" "link_broker_url" {
  statement_id           = "AllowPublicFunctionUrl"
  action                 = "lambda:InvokeFunctionUrl"
  function_name          = module.link_broker.name
  principal              = "*"
  function_url_auth_type = "NONE"
}

# Lambda requires both permissions for a function URL: without this one every call is
# answered 403 before the handler runs (issue #20). The condition limits the grant to calls
# that arrive through the URL, so nobody can invoke the function directly.
resource "aws_lambda_permission" "link_broker_url_invoke" {
  statement_id             = "AllowPublicInvokeViaFunctionUrl"
  action                   = "lambda:InvokeFunction"
  function_name            = module.link_broker.name
  principal                = "*"
  invoked_via_function_url = true
}

resource "aws_lambda_event_source_mapping" "intake" {
  event_source_arn = aws_sqs_queue.intake.arn
  function_name    = module.fn["start-run"].arn
  batch_size       = 1
  depends_on       = [aws_sqs_queue_policy.intake]
}
