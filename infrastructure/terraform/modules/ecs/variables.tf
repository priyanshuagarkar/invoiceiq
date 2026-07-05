variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "aws_region" {
  type = string
}

variable "api_image_uri" {
  description = "Full ECR image URI for the API container."
  type        = string
}

variable "worker_image_uri" {
  description = "Full ECR image URI for the Worker container."
  type        = string
}

variable "api_task_role_arn" {
  type = string
}

variable "worker_task_role_arn" {
  type = string
}

variable "api_execution_role_arn" {
  type = string
}

variable "worker_execution_role_arn" {
  type = string
}
