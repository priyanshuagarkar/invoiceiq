variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "aws_account_id" {
  description = "AWS account ID — used in bucket policies."
  type        = string
}
