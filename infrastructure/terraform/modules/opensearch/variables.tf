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

variable "standby_replicas" {
  description = "Enable standby replicas (ENABLED for production, DISABLED for dev/staging)."
  type        = bool
  default     = false
}
