# Data role: the only principal with S3 and KMS data access, scoped per supplier by the
# supplier_id session tag. Handlers assume it with Tags=[{supplier_id: sup_...}].

data "aws_iam_policy_document" "data_trust" {
  statement {
    sid     = "AssumeWithSupplierTag"
    actions = ["sts:AssumeRole", "sts:TagSession"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${local.account_id}:root"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:RequestTag/supplier_id"
      values   = ["sup_*"]
    }
  }
}

locals {
  supplier_zones = ["quarantine", "clean", "labeled", "artifacts"]
  supplier_tag   = "$${aws:PrincipalTag/supplier_id}"
}

data "aws_iam_policy_document" "data" {
  statement {
    sid     = "SupplierObjects"
    actions = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
    resources = [
      for z in local.supplier_zones : "${local.bucket_arns[z]}/${local.supplier_tag}/*"
    ]
  }

  statement {
    sid       = "SupplierListing"
    actions   = ["s3:ListBucket"]
    resources = [for z in local.supplier_zones : local.bucket_arns[z]]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["${local.supplier_tag}/*"]
    }
  }

  statement {
    sid = "SupplierControlItems"
    actions = [
      "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
      "dynamodb:DeleteItem", "dynamodb:Query",
    ]
    resources = [local.table_arn]
    condition {
      test     = "ForAllValues:StringEquals"
      variable = "dynamodb:LeadingKeys"
      values   = ["SUP#${local.supplier_tag}"]
    }
  }

  statement {
    sid       = "SupplierKeys"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = ["arn:aws:kms:${var.region}:${local.account_id}:key/*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/refinery:supplier_id"
      values   = [local.supplier_tag]
    }
  }

  statement {
    sid       = "PlatformKey"
    actions   = ["kms:GenerateDataKey*", "kms:Decrypt"]
    resources = [aws_kms_key.platform.arn]
  }
}

resource "aws_iam_role" "data" {
  name                 = local.data_role_name
  assume_role_policy   = data.aws_iam_policy_document.data_trust.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "data" {
  name   = "tenant-scoped-data"
  role   = aws_iam_role.data.id
  policy = data.aws_iam_policy_document.data.json
}
