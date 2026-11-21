resource "aws_kms_key" "platform" {
  description             = "refinery ${var.stage} platform key (buckets, control table)"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "platform" {
  name          = "alias/${local.prefix}-platform"
  target_key_id = aws_kms_key.platform.key_id
}
