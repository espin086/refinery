variable "stage" {
  type        = string
  default     = "poc"
  description = "Deployment stage; part of every resource name."
}

variable "region" {
  type    = string
  default = "us-west-2"
}

variable "buckets" {
  type        = map(string)
  description = "Zone name to bucket name (from core)."
}

variable "platform_kms_key_arn" {
  type        = string
  description = "Platform key that encrypts the labeled and datasets zones (from core)."
}

variable "scan_limit_mb" {
  type        = number
  default     = 1024
  description = "Most data one query may scan before Athena cancels it. Caps the price of a mistake."

  validation {
    condition     = var.scan_limit_mb >= 10
    error_message = "Athena's smallest per-query limit is 10 MB."
  }
}

variable "analyst_principal_arns" {
  type        = list(string)
  default     = []
  description = "IAM principals allowed to assume the read-only analyst role. Empty creates no role."
}
