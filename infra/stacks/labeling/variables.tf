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

variable "link_broker_url" {
  type        = string
  default     = ""
  description = "Link broker function URL (ingestion output); empty until that stack exists."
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
  type    = string
  default = ""
}

variable "labeler_emails" {
  type        = list(string)
  default     = []
  description = "Private workforce members; each gets a Cognito user in the labelers group."
}

variable "public_workteam_arn" {
  type        = string
  default     = null
  description = "Amazon Mechanical Turk public workteam. null derives arn:aws:sagemaker:<region>:394669845002:workteam/public-crowd/default; to be confirmed for the region."
}
