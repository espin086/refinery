# One zone bucket: versioned, encrypted, private, TLS-only. Every refinery bucket is created
# through this module (tests/infra/test_policies.py enforces it).

terraform {
  required_version = ">= 1.8"
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "name" {
  type        = string
  description = "Full bucket name."
}

variable "kms_key_arn" {
  type        = string
  description = "Platform KMS key used for SSE-KMS."
}

variable "sse_algorithm" {
  type        = string
  default     = "aws:kms"
  description = "aws:kms (default) or AES256. S3 server access log targets cannot use SSE-KMS."
}

variable "force_destroy" {
  type        = bool
  default     = false
  description = "Empty the bucket (all versions) on destroy. Only the core stack sets this, for refinery destroy --include-data."
}

variable "noncurrent_expiration_days" {
  type        = number
  default     = null
  description = "Expire noncurrent object versions after this many days. null keeps them."
}

variable "expire_prefix_days" {
  type        = map(number)
  default     = {}
  description = "Prefix to days: delete objects under the prefix that many days after they were written (query results)."
}

variable "cors_put_any_origin" {
  type        = bool
  default     = false
  description = "Allow browser PUT from any origin with ExposeHeaders ETag (upload page, multipart)."
}

variable "eventbridge_notifications" {
  type        = bool
  default     = false
  description = "Send S3 events to EventBridge."
}

variable "log_target_bucket" {
  type        = string
  default     = null
  description = "Bucket that receives this bucket's server access logs."
}

variable "log_target_prefix" {
  type        = string
  default     = "access-logs/"
  description = "Prefix for access logs in the target bucket."
}

variable "access_log_source_buckets" {
  type        = list(string)
  default     = []
  description = "Names of buckets allowed to deliver server access logs into this bucket under access-logs/."
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "this" {
  bucket        = var.name
  force_destroy = var.force_destroy
}

resource "aws_s3_bucket_versioning" "this" {
  bucket = aws_s3_bucket.this.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_public_access_block" "this" {
  bucket                  = aws_s3_bucket.this.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  bucket = aws_s3_bucket.this.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = var.sse_algorithm
      kms_master_key_id = var.sse_algorithm == "aws:kms" ? var.kms_key_arn : null
    }
    bucket_key_enabled = var.sse_algorithm == "aws:kms" ? true : null
  }
}

data "aws_iam_policy_document" "this" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.this.arn, "${aws_s3_bucket.this.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  dynamic "statement" {
    for_each = length(var.access_log_source_buckets) > 0 ? [1] : []
    content {
      sid       = "AllowServerAccessLogDelivery"
      effect    = "Allow"
      actions   = ["s3:PutObject"]
      resources = ["${aws_s3_bucket.this.arn}/access-logs/*"]
      principals {
        type        = "Service"
        identifiers = ["logging.s3.amazonaws.com"]
      }
      condition {
        test     = "ArnLike"
        variable = "aws:SourceArn"
        values   = [for b in var.access_log_source_buckets : "arn:aws:s3:::${b}"]
      }
      condition {
        test     = "StringEquals"
        variable = "aws:SourceAccount"
        values   = [data.aws_caller_identity.current.account_id]
      }
    }
  }
}

resource "aws_s3_bucket_policy" "this" {
  bucket     = aws_s3_bucket.this.id
  policy     = data.aws_iam_policy_document.this.json
  depends_on = [aws_s3_bucket_public_access_block.this]
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  bucket     = aws_s3_bucket.this.id
  depends_on = [aws_s3_bucket_versioning.this]

  rule {
    id     = "abort-incomplete-multipart"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  dynamic "rule" {
    for_each = var.noncurrent_expiration_days == null ? [] : [var.noncurrent_expiration_days]
    content {
      id     = "expire-noncurrent-versions"
      status = "Enabled"
      filter {}
      noncurrent_version_expiration {
        noncurrent_days = rule.value
      }
    }
  }

  dynamic "rule" {
    for_each = var.expire_prefix_days
    content {
      id     = "expire-${trim(rule.key, "/")}"
      status = "Enabled"
      filter {
        prefix = rule.key
      }
      expiration {
        days = rule.value
      }
      noncurrent_version_expiration {
        noncurrent_days = 1
      }
    }
  }
}

resource "aws_s3_bucket_cors_configuration" "this" {
  count  = var.cors_put_any_origin ? 1 : 0
  bucket = aws_s3_bucket.this.id
  cors_rule {
    allowed_methods = ["PUT"]
    allowed_origins = ["*"]
    allowed_headers = ["*"]
    expose_headers  = ["ETag"]
    max_age_seconds = 3000
  }
}

resource "aws_s3_bucket_notification" "this" {
  count       = var.eventbridge_notifications ? 1 : 0
  bucket      = aws_s3_bucket.this.id
  eventbridge = true
}

resource "aws_s3_bucket_logging" "this" {
  count         = var.log_target_bucket == null ? 0 : 1
  bucket        = aws_s3_bucket.this.id
  target_bucket = var.log_target_bucket
  target_prefix = var.log_target_prefix
}

output "id" {
  value = aws_s3_bucket.this.id
}

output "arn" {
  value = aws_s3_bucket.this.arn
}
