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

variable "dlc_account" {
  type = map(string)
  default = {
    "us-west-2" = "763104351884"
  }
  description = "AWS Deep Learning Containers registry account per region."
}

variable "training_image_tag" {
  type        = string
  default     = "2.5.1-gpu-py311-cu124-ubuntu22.04"
  description = "PyTorch GPU training image tag. Confirm it exists in the AWS Deep Learning Containers image list before training."
}

variable "training_image_uri" {
  type        = string
  default     = null
  description = "Training image. null derives the AWS DLC pytorch-training image from dlc_account and training_image_tag."
}
