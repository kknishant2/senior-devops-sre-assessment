output "ecr_repository_url" {
  value = aws_ecr_repository.service.repository_url
}

output "database_secret_arn" {
  value     = aws_secretsmanager_secret.database.arn
  sensitive = true
}

output "events_queue_url" {
  value = aws_sqs_queue.events.url
}
