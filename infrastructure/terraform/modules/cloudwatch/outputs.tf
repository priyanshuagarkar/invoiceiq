output "alarm_sns_topic_arn" {
  description = "ARN of the SNS topic used for CloudWatch alarm notifications."
  value       = aws_sns_topic.alarms.arn
}

output "api_log_group_name" {
  description = "CloudWatch log group name for the API service."
  value       = aws_cloudwatch_log_group.api.name
}

output "worker_log_group_name" {
  description = "CloudWatch log group name for the worker service."
  value       = aws_cloudwatch_log_group.worker.name
}

output "dashboard_name" {
  description = "Name of the operations CloudWatch dashboard."
  value       = aws_cloudwatch_dashboard.operations.dashboard_name
}
