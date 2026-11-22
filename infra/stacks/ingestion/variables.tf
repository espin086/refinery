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
    condition     = contains(["comprehend", "comprehend+gliner", "comprehend+entities", "comprehend+entities+gliner", "none"], var.ner)
    error_message = "ner must be comprehend, comprehend+gliner, comprehend+entities, comprehend+entities+gliner or none."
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

variable "deidentify_image_uri" {
  type        = string
  default     = ""
  description = "Container image for the deidentify function, built by scripts/build_deidentify_image.py. Empty keeps the zip package. Required when ner includes gliner."
}

variable "deidentify_memory_mb" {
  type        = number
  default     = 3008
  description = "Memory for the deidentify function when it runs from the container image. The model needs about 1.5 GB."
}

variable "shard_bytes" {
  type        = number
  default     = 0
  description = "Target size of a quarantine shard in bytes. 0 keeps the parser's default. The open model is slower than the Comprehend calls, so use small shards with it (for example 150000)."
}

variable "gliner_threshold" {
  type        = number
  default     = 0.7
  description = "Confidence at or above which the open model's finds are replaced when ner is comprehend+gliner. Higher is more precise and catches less."
}

variable "recall_gate" {
  type        = string
  default     = "record"
  description = "record: measure recall where a run has ground truth and never hold the run. enforce: hold a run below recall_threshold or with a leaked value."
  validation {
    condition     = contains(["record", "enforce"], var.recall_gate)
    error_message = "recall_gate must be record or enforce."
  }
}
