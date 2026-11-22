# Repository for the deidentify container image (issue #27). The image carries an open model that
# does not fit a zip package. Build and push with scripts/build_deidentify_image.py.

resource "aws_ecr_repository" "deidentify" {
  name                 = "${local.prefix}-deidentify"
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_ecr_lifecycle_policy" "deidentify" {
  repository = aws_ecr_repository.deidentify.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep the five newest images."
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 5 }
      action       = { type = "expire" }
    }]
  })
}

# Lambda pulls the image with its service principal, limited to functions in this account.
data "aws_iam_policy_document" "deidentify_pull" {
  statement {
    sid     = "LambdaPull"
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:sourceArn"
      values   = ["arn:aws:lambda:${var.region}:${local.account_id}:function:*"]
    }
  }
}

resource "aws_ecr_repository_policy" "deidentify" {
  repository = aws_ecr_repository.deidentify.name
  policy     = data.aws_iam_policy_document.deidentify_pull.json
}
