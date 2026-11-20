locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"

  has_state_machine = var.state_machine_arn != ""
  has_dlq           = var.intake_dlq_name != ""
}
