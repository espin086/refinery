output "state_machine_arn" {
  value = aws_sfn_state_machine.pipeline.arn
}

output "intake_queue_url" {
  value = aws_sqs_queue.intake.url
}

output "intake_dlq_name" {
  value = aws_sqs_queue.intake_dlq.name
}

output "function_names" {
  description = "Function names the observability stack alarms on."
  value = [
    module.fn["deidentify"].name,
    module.fn["prelabel"].name,
    module.link_broker.name,
  ]
}

output "link_broker_url" {
  value = aws_lambda_function_url.link_broker.function_url
}

output "ner" {
  value = var.ner
}

output "recall_threshold" {
  value = var.recall_threshold
}

output "prelabel_model_id" {
  value = var.prelabel_model_id
}

output "deidentify_repository_url" {
  value       = aws_ecr_repository.deidentify.repository_url
  description = "Push the deidentify container image here (scripts/build_deidentify_image.py)."
}
