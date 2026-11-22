variable "stage" {
  type        = string
  default     = "poc"
  description = "Deployment stage; part of every resource name."
}

variable "region" {
  type    = string
  default = "us-west-2"
}

# Outputs of the core stack, fed by the CLI through a generated -var-file JSON.
variable "table" {
  type        = string
  description = "Control table name (core output)."
}

variable "buckets" {
  type        = map(string)
  description = "Zone -> bucket name (core output)."
}

variable "platform_kms_key_arn" {
  type = string
}

variable "data_role_arn" {
  type = string
}

variable "lambda_zip_path" {
  type        = string
  default     = "../../../build/lambda.zip"
  description = "Zip built by scripts/build_lambda.py."
}


variable "ner" {
  type    = string
  default = "comprehend"
  validation {
    condition     = contains(["comprehend", "comprehend+entities", "none"], var.ner)
    error_message = "ner must be comprehend, comprehend+entities or none."
  }
}

variable "recall_threshold" {
  type    = number
  default = 0.99
}

variable "prelabel_model_id" {
  type        = string
  description = "Bedrock model id or inference profile id used for pre-labels."
}

variable "pipeline_concurrency" {
  type        = number
  default     = 20
  description = "Default Map concurrency for Deidentify and Prelabel."
}

variable "sns_notice_arn" {
  type        = string
  default     = ""
  description = "Notice topic (observability output). Accepted so one var file feeds every stack; the stack has no use for it yet and does not depend on it."
}
