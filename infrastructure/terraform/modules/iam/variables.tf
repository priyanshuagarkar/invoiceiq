variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "aws_account_id" {
  type = string
}

variable "aws_region" {
  type = string
}

variable "s3_raw_bucket_arn" {
  type = string
}

variable "s3_processed_bucket_arn" {
  type = string
}

variable "sqs_queue_arn" {
  type = string
}

variable "sqs_dlq_arn" {
  type = string
}

variable "opensearch_collection_arn" {
  type = string
}

variable "dynamodb_table_arns" {
  description = "List of DynamoDB table ARNs (including /index/* suffixes)."
  type        = list(string)
}
