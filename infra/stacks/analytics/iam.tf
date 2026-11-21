# Read-only analyst access as one managed policy. Attach it to the identity that opens the
# Athena console (an SSO permission set, or the optional role below). It reads the ledger
# batches, published datasets and the control snapshot. It cannot read raw text: the
# quarantine bucket is denied outright, and the clean zone and labeled `final/` shards are
# simply not granted.

data "aws_iam_policy_document" "analyst" {
  statement {
    sid = "RunQueriesInTheWorkgroup"
    actions = [
      "athena:StartQueryExecution", "athena:StopQueryExecution", "athena:GetQueryExecution",
      "athena:GetQueryResults", "athena:GetQueryResultsStream", "athena:ListQueryExecutions",
      "athena:BatchGetQueryExecution", "athena:GetWorkGroup", "athena:ListNamedQueries",
      "athena:GetNamedQuery", "athena:BatchGetNamedQuery",
    ]
    resources = [aws_athena_workgroup.main.arn]
  }

  statement {
    sid       = "FindTheWorkgroupAndCatalog"
    actions   = ["athena:ListWorkGroups", "athena:ListDataCatalogs", "athena:GetDataCatalog", "athena:ListDatabases", "athena:ListTableMetadata", "athena:GetTableMetadata"]
    resources = ["*"]
  }

  statement {
    sid = "ReadTheCatalog"
    actions = [
      "glue:GetDatabase", "glue:GetDatabases", "glue:GetTable", "glue:GetTables",
      "glue:GetPartition", "glue:GetPartitions", "glue:BatchGetPartition",
    ]
    resources = [local.catalog_arn, local.database_arn, local.tables_arn]
  }

  statement {
    sid     = "ReadQueryableObjects"
    actions = ["s3:GetObject"]
    resources = [
      "${local.bucket_arn["datasets"]}/*",
      "${local.bucket_arn["labeled"]}/*/*/judgments/*",
      "${local.bucket_arn["labeled"]}/*/*/prelabel/*",
      "${local.bucket_arn["artifacts"]}/analytics/*",
    ]
  }

  statement {
    sid       = "ListQueryableBuckets"
    actions   = ["s3:ListBucket", "s3:GetBucketLocation"]
    resources = [local.bucket_arn["datasets"], local.bucket_arn["labeled"], local.bucket_arn["artifacts"]]
  }

  statement {
    sid       = "WriteAndReadResults"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${local.bucket_arn["artifacts"]}/${local.results_prefix}*"]
  }

  statement {
    sid       = "DecryptThroughS3Only"
    actions   = ["kms:Decrypt", "kms:DescribeKey"]
    resources = [var.platform_kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["s3.${var.region}.amazonaws.com"]
    }
  }

  statement {
    sid       = "NeverRawText"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = ["arn:aws:s3:::${local.prefix}-quarantine-*", "arn:aws:s3:::${local.prefix}-quarantine-*/*"]
  }
}

resource "aws_iam_policy" "analyst" {
  name        = "${local.prefix}-analytics"
  description = "Read-only Athena access to the refinery ${var.stage} ledger, datasets and control snapshot."
  policy      = data.aws_iam_policy_document.analyst.json
}

data "aws_iam_policy_document" "analyst_trust" {
  count = length(var.analyst_principal_arns) > 0 ? 1 : 0
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = var.analyst_principal_arns
    }
  }
}

resource "aws_iam_role" "analyst" {
  count                = length(var.analyst_principal_arns) > 0 ? 1 : 0
  name                 = "${local.prefix}-analyst"
  assume_role_policy   = data.aws_iam_policy_document.analyst_trust[0].json
  max_session_duration = 3600
}

resource "aws_iam_role_policy_attachment" "analyst" {
  count      = length(var.analyst_principal_arns) > 0 ? 1 : 0
  role       = aws_iam_role.analyst[0].name
  policy_arn = aws_iam_policy.analyst.arn
}
