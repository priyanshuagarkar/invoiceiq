# ── Provider ──────────────────────────────────────────────────────────────────

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "InvoiceIQ"
      Environment = var.environment
      ManagedBy   = "Terraform"
      Repository  = "invoiceiq"
    }
  }
}

# ── Data Sources ──────────────────────────────────────────────────────────────

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

# ── Locals ────────────────────────────────────────────────────────────────────

locals {
  prefix         = "${var.project_name}-${var.environment}"
  aws_account_id = data.aws_caller_identity.current.account_id
  aws_region     = data.aws_region.current.name
}

# ── DynamoDB ──────────────────────────────────────────────────────────────────

module "dynamodb" {
  source = "./modules/dynamodb"
  prefix = local.prefix
}

# ── S3 ────────────────────────────────────────────────────────────────────────

module "s3" {
  source         = "./modules/s3"
  prefix         = local.prefix
  aws_account_id = local.aws_account_id
}

# ── SQS ───────────────────────────────────────────────────────────────────────

module "sqs" {
  source = "./modules/sqs"
  prefix = local.prefix
}

# ── EventBridge ───────────────────────────────────────────────────────────────

module "eventbridge" {
  source            = "./modules/eventbridge"
  prefix            = local.prefix
  s3_raw_bucket_arn = module.s3.invoices_raw_bucket_arn
  sqs_queue_arn     = module.sqs.processing_queue_arn
  sqs_queue_url     = module.sqs.processing_queue_url
}

# ── OpenSearch Serverless ─────────────────────────────────────────────────────

module "opensearch" {
  source             = "./modules/opensearch"
  prefix             = local.prefix
  aws_account_id     = local.aws_account_id
  aws_region         = local.aws_region
  standby_replicas   = var.opensearch_standby_replicas
}

# ── IAM ───────────────────────────────────────────────────────────────────────

module "iam" {
  source                     = "./modules/iam"
  prefix                     = local.prefix
  aws_account_id             = local.aws_account_id
  aws_region                 = local.aws_region
  s3_raw_bucket_arn          = module.s3.invoices_raw_bucket_arn
  s3_processed_bucket_arn    = module.s3.invoices_processed_bucket_arn
  sqs_queue_arn              = module.sqs.processing_queue_arn
  sqs_dlq_arn                = module.sqs.dlq_arn
  opensearch_collection_arn  = module.opensearch.collection_arn
  dynamodb_table_arns        = module.dynamodb.all_table_arns
}

# ── ECS Fargate ───────────────────────────────────────────────────────────────

module "ecs" {
  source                    = "./modules/ecs"
  prefix                    = local.prefix
  aws_region                = local.aws_region
  api_image_uri             = var.api_image_uri
  worker_image_uri          = var.worker_image_uri
  api_task_role_arn         = module.iam.api_task_role_arn
  worker_task_role_arn      = module.iam.worker_task_role_arn
  api_execution_role_arn    = module.iam.api_execution_role_arn
  worker_execution_role_arn = module.iam.worker_execution_role_arn
}

# ── CloudWatch Dashboards + Alarms ────────────────────────────────────────────

module "cloudwatch" {
  source         = "./modules/cloudwatch"
  prefix         = local.prefix
  environment    = var.environment
  aws_account_id = local.aws_account_id
  aws_region     = local.aws_region
  sqs_queue_name = "${local.prefix}-invoice-processing"
  sqs_dlq_name   = "${local.prefix}-invoice-processing-dlq"
  alarm_email    = var.alarm_email
}

# ── WAF ───────────────────────────────────────────────────────────────────────

module "waf" {
  source              = "./modules/waf"
  prefix              = local.prefix
  rate_limit_per_5min = 1000
}

# ── AWS Budgets ───────────────────────────────────────────────────────────────

resource "aws_budgets_budget" "monthly" {
  name         = "${local.prefix}-monthly-budget"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_sns_topic_arns  = [module.cloudwatch.alarm_sns_topic_arn]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_sns_topic_arns  = [module.cloudwatch.alarm_sns_topic_arn]
  }
}
