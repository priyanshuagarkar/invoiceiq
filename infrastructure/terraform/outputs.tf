output "environment" {
  description = "Active deployment environment."
  value       = var.environment
}

output "prefix" {
  description = "Resource name prefix used for all provisioned resources."
  value       = local.prefix
}

# ── DynamoDB ──────────────────────────────────────────────────────────────────

output "dynamodb_invoices_table_name" {
  description = "Name of the invoices DynamoDB table."
  value       = module.dynamodb.invoices_table_name
}

output "dynamodb_approvals_table_name" {
  value = module.dynamodb.approvals_table_name
}

output "dynamodb_vendors_table_name" {
  value = module.dynamodb.vendors_table_name
}

output "dynamodb_pos_table_name" {
  value = module.dynamodb.pos_table_name
}

output "dynamodb_events_table_name" {
  value = module.dynamodb.events_table_name
}

# ── S3 ────────────────────────────────────────────────────────────────────────

output "s3_invoices_raw_bucket" {
  description = "S3 bucket for raw uploaded invoice documents."
  value       = module.s3.invoices_raw_bucket_name
}

output "s3_invoices_processed_bucket" {
  description = "S3 bucket for processed invoice documents."
  value       = module.s3.invoices_processed_bucket_name
}

# ── SQS ───────────────────────────────────────────────────────────────────────

output "sqs_processing_queue_url" {
  description = "URL of the invoice processing SQS queue."
  value       = module.sqs.processing_queue_url
}

output "sqs_dlq_url" {
  description = "URL of the invoice processing dead-letter queue."
  value       = module.sqs.dlq_url
}

# ── OpenSearch ─────────────────────────────────────────────────────────────────

output "opensearch_endpoint" {
  description = "OpenSearch Serverless collection endpoint."
  value       = module.opensearch.collection_endpoint
}

# ── IAM ───────────────────────────────────────────────────────────────────────

output "api_task_role_arn" {
  description = "IAM role ARN for the ECS API task."
  value       = module.iam.api_task_role_arn
}

output "worker_task_role_arn" {
  description = "IAM role ARN for the ECS Worker task."
  value       = module.iam.worker_task_role_arn
}

# ── Observability ─────────────────────────────────────────────────────────────

output "cloudwatch_dashboard_name" {
  description = "Name of the CloudWatch operations dashboard."
  value       = module.cloudwatch.dashboard_name
}

output "alarm_sns_topic_arn" {
  description = "SNS topic ARN for CloudWatch alarm notifications."
  value       = module.cloudwatch.alarm_sns_topic_arn
}

output "waf_web_acl_arn" {
  description = "ARN of the WAF Web ACL — attach to ALB or CloudFront."
  value       = module.waf.web_acl_arn
}
