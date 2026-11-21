locals {
  account_id = data.aws_caller_identity.current.account_id
  prefix     = "refinery-${var.stage}"

  table_arn          = "arn:aws:dynamodb:${var.region}:${local.account_id}:table/${var.table}"
  state_machine_name = "${local.prefix}-pipeline"
  # Built from the name, not from the resource, so start-run's policy and environment do not
  # depend on the state machine (which depends on the functions).
  state_machine_arn = "arn:aws:states:${var.region}:${local.account_id}:stateMachine:${local.state_machine_name}"
}
