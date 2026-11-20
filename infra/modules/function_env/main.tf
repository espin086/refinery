# The environment variables every refinery Lambda gets (docs/dev/CONTRACTS.md section 5).
# Bucket and table names come from the core stack's outputs; the state machine ARN is built
# from its name so that no stack needs another stack's state.

terraform {
  required_version = ">= 1.8"
}

variable "stage" {
  type = string
}

variable "account_id" {
  type = string
}

variable "region" {
  type = string
}

variable "table" {
  type = string
}

variable "buckets" {
  type = map(string)
}

variable "data_role_arn" {
  type = string
}

variable "ner" {
  type    = string
  default = "comprehend"
}

variable "recall_threshold" {
  type    = number
  default = 0.99
}

variable "prelabel_model_id" {
  type    = string
  default = ""
}

variable "link_broker_url" {
  type    = string
  default = ""
}

output "values" {
  value = {
    REFINERY_STAGE             = var.stage
    REFINERY_ACCOUNT_ID        = var.account_id
    REFINERY_REGION            = var.region
    REFINERY_TABLE             = var.table
    REFINERY_BUCKET_QUARANTINE = var.buckets["quarantine"]
    REFINERY_BUCKET_CLEAN      = var.buckets["clean"]
    REFINERY_BUCKET_LABELED    = var.buckets["labeled"]
    REFINERY_BUCKET_DATASETS   = var.buckets["datasets"]
    REFINERY_BUCKET_ARTIFACTS  = var.buckets["artifacts"]
    REFINERY_DATA_ROLE_ARN     = var.data_role_arn
    REFINERY_STATE_MACHINE_ARN = "arn:aws:states:${var.region}:${var.account_id}:stateMachine:refinery-${var.stage}-pipeline"
    REFINERY_NER               = var.ner
    REFINERY_RECALL_THRESHOLD  = tostring(var.recall_threshold)
    REFINERY_PRELABEL_MODEL_ID = var.prelabel_model_id
    REFINERY_LINK_BROKER_URL   = var.link_broker_url
    REFINERY_LOG_LEVEL         = "INFO"
  }
}
