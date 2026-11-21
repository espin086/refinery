# Private labeling workforce: Cognito user pool -> SageMaker workforce -> workteam.
# An account may have only one private workforce per region; see infra/README.md.

resource "aws_cognito_user_pool" "labelers" {
  name                     = "${local.prefix}-labelers"
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  admin_create_user_config {
    allow_admin_create_user_only = true
  }
}

resource "aws_cognito_user_pool_domain" "labelers" {
  domain       = "${local.prefix}-${local.account_id}"
  user_pool_id = aws_cognito_user_pool.labelers.id
}

resource "aws_cognito_user_pool_client" "labelers" {
  name                                 = "${local.prefix}-labeling"
  user_pool_id                         = aws_cognito_user_pool.labelers.id
  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code", "implicit"]
  allowed_oauth_scopes                 = ["email", "openid", "profile"]
  supported_identity_providers         = ["COGNITO"]
  # Placeholder: SageMaker sets the real callback URLs when the workforce is created.
  callback_urls = ["https://example.com/callback"]

  lifecycle {
    ignore_changes = [callback_urls, logout_urls]
  }
}

resource "aws_cognito_user_group" "labelers" {
  name         = "labelers"
  user_pool_id = aws_cognito_user_pool.labelers.id
}

resource "aws_cognito_user" "labeler" {
  for_each     = toset(var.labeler_emails)
  user_pool_id = aws_cognito_user_pool.labelers.id
  username     = each.value
  attributes = {
    email          = each.value
    email_verified = "true"
  }
}

resource "aws_cognito_user_in_group" "labeler" {
  for_each     = toset(var.labeler_emails)
  user_pool_id = aws_cognito_user_pool.labelers.id
  group_name   = aws_cognito_user_group.labelers.name
  username     = aws_cognito_user.labeler[each.key].username
}

resource "aws_sagemaker_workforce" "private" {
  workforce_name = "${local.prefix}-labelers"

  cognito_config {
    client_id = aws_cognito_user_pool_client.labelers.id
    user_pool = aws_cognito_user_pool_domain.labelers.user_pool_id
  }
}

resource "aws_sagemaker_workteam" "private" {
  workteam_name  = "${local.prefix}-private"
  workforce_name = aws_sagemaker_workforce.private.workforce_name
  description    = "refinery ${var.stage} private labelers"

  member_definition {
    cognito_member_definition {
      client_id  = aws_cognito_user_pool_client.labelers.id
      user_pool  = aws_cognito_user_pool_domain.labelers.user_pool_id
      user_group = aws_cognito_user_group.labelers.name
    }
  }
}

data "aws_iam_policy_document" "sagemaker_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "labeling" {
  statement {
    sid       = "GroundTruthObjects"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${local.bucket_arns["labeled"]}/*/*/gt/*"]
  }
  statement {
    sid       = "ListLabeled"
    actions   = ["s3:ListBucket"]
    resources = [local.bucket_arns["labeled"]]
  }
  statement {
    sid       = "AnnotationLambdas"
    actions   = ["lambda:InvokeFunction"]
    resources = [module.fn["gt-pre"].arn, module.fn["gt-post"].arn]
  }
  statement {
    sid       = "PlatformKey"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*", "kms:DescribeKey"]
    resources = [var.platform_kms_key_arn]
  }
  statement {
    sid       = "Logs"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/sagemaker/*"]
  }
}

resource "aws_iam_role" "labeling" {
  name               = "${local.prefix}-labeling"
  assume_role_policy = data.aws_iam_policy_document.sagemaker_trust.json
}

resource "aws_iam_role_policy" "labeling" {
  name   = "labeling"
  role   = aws_iam_role.labeling.id
  policy = data.aws_iam_policy_document.labeling.json
}
