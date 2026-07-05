variable "project_name" {
  description = "Project identifier used as a prefix for all resources."
  type        = string
  default     = "invoiceiq"
}

variable "environment" {
  description = "Deployment environment. Matches the Terraform workspace name."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod"
  }
}

variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "us-east-1"
}

variable "api_image_uri" {
  description = "Full ECR image URI for the API container (e.g. 123456789.dkr.ecr.us-east-1.amazonaws.com/invoiceiq-api:latest)."
  type        = string
  default     = "public.ecr.aws/nginx/nginx:latest" # placeholder until ECR is populated
}

variable "worker_image_uri" {
  description = "Full ECR image URI for the Worker container."
  type        = string
  default     = "public.ecr.aws/nginx/nginx:latest" # placeholder until ECR is populated
}

variable "vpc_id" {
  description = "VPC ID where ECS tasks and OpenSearch will run."
  type        = string
  default     = ""
}

variable "private_subnet_ids" {
  description = "Private subnet IDs for ECS tasks and OpenSearch."
  type        = list(string)
  default     = []
}

variable "public_subnet_ids" {
  description = "Public subnet IDs for the Application Load Balancer."
  type        = list(string)
  default     = []
}

variable "opensearch_standby_replicas" {
  description = "Enable standby replicas for OpenSearch Serverless (recommended for production)."
  type        = bool
  default     = false
}

variable "alarm_email" {
  description = "Email address for CloudWatch alarm notifications (leave empty to skip)."
  type        = string
  default     = ""
}

variable "monthly_budget_usd" {
  description = "Monthly AWS spend budget in USD. Alert fires at 80% and 100%."
  type        = number
  default     = 50
}
