variable "stage" {
  type        = string
  default     = "poc"
  description = "Deployment stage; part of every resource name."
}

variable "region" {
  type    = string
  default = "us-west-2"
}

variable "alert_email" {
  type        = string
  description = "Address subscribed to the urgent and notice SNS topics."
}

variable "monthly_budget_usd" {
  type    = number
  default = 100
}

# Optional cross-stack targets. An empty value skips the alarms and rules that need it, so
# observability can be applied before or after the other stacks.
variable "state_machine_arn" {
  type    = string
  default = ""
}

variable "intake_dlq_name" {
  type    = string
  default = ""
}

variable "alarm_function_names" {
  type        = list(string)
  default     = []
  description = "Lambda function names to alarm on errors (deidentify, prelabel, link-broker)."
}
