variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "s3_raw_bucket_arn" {
  description = "ARN of the raw invoice S3 bucket — event source for the rule."
  type        = string
}

variable "sqs_queue_arn" {
  description = "ARN of the invoice processing SQS queue — event target."
  type        = string
}

variable "sqs_queue_url" {
  description = "URL of the invoice processing SQS queue — used for queue policy."
  type        = string
}
