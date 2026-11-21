# Every bucket goes through modules/zone_bucket.

module "bucket_quarantine" {
  source                     = "../../modules/zone_bucket"
  name                       = local.bucket_names["quarantine"]
  force_destroy              = var.force_destroy
  kms_key_arn                = aws_kms_key.platform.arn
  noncurrent_expiration_days = 30
  eventbridge_notifications  = true
  # CORS allows PUT from any origin: the link broker's function URL origin is not known at
  # plan time, and uploads are authorised by presigned URLs, not by origin.
  cors_put_any_origin = true
}

module "bucket_clean" {
  source        = "../../modules/zone_bucket"
  name          = local.bucket_names["clean"]
  force_destroy = var.force_destroy
  kms_key_arn   = aws_kms_key.platform.arn
}

module "bucket_labeled" {
  source        = "../../modules/zone_bucket"
  name          = local.bucket_names["labeled"]
  force_destroy = var.force_destroy
  kms_key_arn   = aws_kms_key.platform.arn
}

module "bucket_datasets" {
  source            = "../../modules/zone_bucket"
  name              = local.bucket_names["datasets"]
  force_destroy     = var.force_destroy
  kms_key_arn       = aws_kms_key.platform.arn
  log_target_bucket = local.bucket_names["artifacts"]
  log_target_prefix = "access-logs/"
  depends_on        = [module.bucket_artifacts]
}

# S3 server access logs cannot be delivered to a bucket encrypted with a KMS key, so the
# artifacts bucket (log target) uses SSE-S3. It holds training outputs, not supplier data.
module "bucket_artifacts" {
  source                    = "../../modules/zone_bucket"
  name                      = local.bucket_names["artifacts"]
  force_destroy             = var.force_destroy
  kms_key_arn               = aws_kms_key.platform.arn
  sse_algorithm             = "AES256"
  access_log_source_buckets = [local.bucket_names["datasets"]]
  # Athena query results (analytics stack) are copies of data held elsewhere.
  expire_prefix_days = { "athena-results/" = 30 }
}
