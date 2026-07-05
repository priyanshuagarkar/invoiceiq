variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "environment" {
  description = "Deployment environment (dev / staging / production)."
  type        = string
}

variable "aws_account_id" {
  description = "AWS account ID."
  type        = string
}

variable "aws_region" {
  description = "AWS region."
  type        = string
}

variable "sqs_queue_name" {
  description = "Name of the invoice processing SQS queue."
  type        = string
}

variable "sqs_dlq_name" {
  description = "Name of the invoice processing DLQ."
  type        = string
}

variable "alarm_email" {
  description = "Email address for CloudWatch alarm notifications."
  type        = string
  default     = ""
}

variable "error_rate_threshold" {
  description = "API error rate (%) that triggers the HighErrorRate alarm."
  type        = number
  default     = 5
}

variable "sqs_backlog_threshold" {
  description = "SQS ApproximateNumberOfMessagesVisible count that triggers backlog alarm."
  type        = number
  default     = 100
}

variable "bedrock_throttle_threshold" {
  description = "Bedrock throttling error count that triggers the alarm."
  type        = number
  default     = 10
}
