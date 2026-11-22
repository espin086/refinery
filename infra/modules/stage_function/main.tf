# One Lambda function with its log group and execution role. The role carries logging, X-Ray,
# the shared control-table statements and an optional extra policy; it never carries S3 or KMS data permissions on its own
# (tenant data is reached by assuming the data role).

terraform {
  required_version = ">= 1.8"
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "function_name" {
  type = string
}

variable "handler" {
  type = string
}

variable "zip_path" {
  type = string
}

variable "image_uri" {
  type        = string
  default     = null
  description = "Container image for the function. When set, the zip and handler are not used."
}

variable "memory_size" {
  type    = number
  default = 256
}

variable "timeout" {
  type    = number
  default = 60
}

variable "environment" {
  type    = map(string)
  default = {}
}

variable "region" {
  type = string
}

variable "table_arn" {
  type        = string
  description = "Control table ARN."
}

variable "data_role_arn" {
  type = string
}

variable "platform_kms_key_arn" {
  type = string
}

variable "attach_extra_policy" {
  type        = bool
  default     = false
  description = "True when extra_policy_json is set. A separate flag keeps count known at plan time."
}

variable "extra_policy_json" {
  type    = string
  default = null
}

variable "reserved_concurrency" {
  type    = number
  default = -1
}

variable "log_retention_days" {
  type    = number
  default = 30
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/aws/lambda/${var.function_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_iam_role" "this" {
  name               = var.function_name
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "base" {
  source_policy_documents = var.attach_extra_policy ? [var.extra_policy_json] : []

  statement {
    sid       = "AssumeDataRole"
    actions   = ["sts:AssumeRole", "sts:TagSession"]
    resources = [var.data_role_arn]
  }
  statement {
    sid = "ControlTableSharedItems"
    actions = [
      "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
      "dynamodb:DeleteItem", "dynamodb:Query",
    ]
    resources = [var.table_arn]
    condition {
      test     = "ForAllValues:StringLike"
      variable = "dynamodb:LeadingKeys"
      values   = ["TOKEN#*", "SHARE#*", "BUYER#*"]
    }
  }
  statement {
    sid       = "ControlTableKeyViaDynamoDB"
    actions   = ["kms:Decrypt", "kms:Encrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [var.platform_kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["dynamodb.${var.region}.amazonaws.com"]
    }
  }
  statement {
    sid       = "Logging"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.this.arn}:*"]
  }
  statement {
    # X-Ray write actions do not support resource-level scoping.
    sid       = "XRay"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords"]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "base" {
  name   = "base"
  role   = aws_iam_role.this.id
  policy = data.aws_iam_policy_document.base.json
}

resource "aws_lambda_function" "this" {
  function_name                  = var.function_name
  role                           = aws_iam_role.this.arn
  package_type                   = var.image_uri == null ? "Zip" : "Image"
  image_uri                      = var.image_uri
  runtime                        = var.image_uri == null ? "python3.12" : null
  architectures                  = ["arm64"]
  handler                        = var.image_uri == null ? var.handler : null
  filename                       = var.image_uri == null ? var.zip_path : null
  source_code_hash               = var.image_uri == null ? filebase64sha256(var.zip_path) : null
  memory_size                    = var.memory_size
  timeout                        = var.timeout
  reserved_concurrent_executions = var.reserved_concurrency

  tracing_config {
    mode = "Active"
  }

  environment {
    variables = var.environment
  }

  depends_on = [aws_cloudwatch_log_group.this, aws_iam_role_policy.base]
}

output "arn" {
  value = aws_lambda_function.this.arn
}

output "name" {
  value = aws_lambda_function.this.function_name
}

output "role_arn" {
  value = aws_iam_role.this.arn
}

output "role_name" {
  value = aws_iam_role.this.name
}

output "invoke_arn" {
  value = aws_lambda_function.this.invoke_arn
}
