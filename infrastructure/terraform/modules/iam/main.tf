# ── ECS Task Execution Role (shared) ─────────────────────────────────────────
# Allows ECS to pull images and write logs — same pattern for API and worker.

resource "aws_iam_role" "ecs_execution" {
  name = "${var.prefix}-ecs-execution"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# ── API Task Role ──────────────────────────────────────────────────────────────
# Minimal permissions needed by the FastAPI process at runtime.

resource "aws_iam_role" "api_task" {
  name = "${var.prefix}-api-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_policy" "api_task_policy" {
  name        = "${var.prefix}-api-task-policy"
  description = "Least-privilege policy for the InvoiceIQ API ECS task."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # DynamoDB — read/write invoices, vendors, approvals, POs, events
      {
        Sid    = "DynamoDBAccess"
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query",
          "dynamodb:Scan",
          "dynamodb:BatchGetItem",
          "dynamodb:BatchWriteItem"
        ]
        Resource = var.dynamodb_table_arns
      },
      # S3 — read raw invoices, read/write processed invoices, put raw uploads
      {
        Sid    = "S3InvoiceAccess"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:DeleteObject",
          "s3:GetObjectVersion"
        ]
        Resource = [
          "${var.s3_raw_bucket_arn}/*",
          "${var.s3_processed_bucket_arn}/*"
        ]
      },
      {
        Sid      = "S3ListBuckets"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = [var.s3_raw_bucket_arn, var.s3_processed_bucket_arn]
      },
      # SQS — send messages only (API publishes, does not consume)
      {
        Sid      = "SQSSendMessage"
        Effect   = "Allow"
        Action   = ["sqs:SendMessage", "sqs:GetQueueAttributes"]
        Resource = [var.sqs_queue_arn]
      },
      # OpenSearch — read/write
      {
        Sid    = "OpenSearchAccess"
        Effect = "Allow"
        Action = ["aoss:APIAccessAll"]
        Resource = [var.opensearch_collection_arn]
      },
      # Secrets Manager — read only (no create/delete)
      {
        Sid    = "SecretsManagerRead"
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue",
          "secretsmanager:DescribeSecret"
        ]
        Resource = [
          "arn:aws:secretsmanager:${var.aws_region}:${var.aws_account_id}:secret:${var.prefix}/*"
        ]
      },
      # Parameter Store — read only
      {
        Sid    = "ParameterStoreRead"
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:GetParametersByPath"
        ]
        Resource = [
          "arn:aws:ssm:${var.aws_region}:${var.aws_account_id}:parameter/${var.prefix}/*"
        ]
      },
      # CloudWatch — write structured logs and custom metrics
      {
        Sid    = "CloudWatchLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents",
          "logs:DescribeLogStreams"
        ]
        Resource = [
          "arn:aws:logs:${var.aws_region}:${var.aws_account_id}:log-group:/invoiceiq/*"
        ]
      },
      {
        Sid    = "CloudWatchMetrics"
        Effect = "Allow"
        Action = ["cloudwatch:PutMetricData"]
        Resource = ["*"]
        Condition = {
          StringEquals = {
            "cloudwatch:namespace" = "InvoiceIQ/Processing"
          }
        }
      },
      # X-Ray — write traces
      {
        Sid    = "XRayAccess"
        Effect = "Allow"
        Action = [
          "xray:PutTraceSegments",
          "xray:PutTelemetryRecords"
        ]
        Resource = ["*"]
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "api_task_policy" {
  role       = aws_iam_role.api_task.name
  policy_arn = aws_iam_policy.api_task_policy.arn
}

# ── Worker Task Role ──────────────────────────────────────────────────────────
# Broader permissions: calls Textract, Bedrock, Step Functions, SQS consume.

resource "aws_iam_role" "worker_task" {
  name = "${var.prefix}-worker-task"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_policy" "worker_task_policy" {
  name        = "${var.prefix}-worker-task-policy"
  description = "Least-privilege policy for the InvoiceIQ Worker ECS task."

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # DynamoDB — same as API
      {
        Sid    = "DynamoDBAccess"
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:UpdateItem",
          "dynamodb:DeleteItem",
          "dynamodb:Query",
          "dynamodb:Scan",
          "dynamodb:BatchGetItem",
          "dynamodb:BatchWriteItem"
        ]
        Resource = var.dynamodb_table_arns
      },
      # S3 — read raw invoices, write processed results, write graph state
      {
        Sid    = "S3InvoiceAccess"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:PutObject",
          "s3:GetObjectVersion"
        ]
        Resource = [
          "${var.s3_raw_bucket_arn}/*",
          "${var.s3_processed_bucket_arn}/*"
        ]
      },
      # SQS — consume messages from processing queue
      {
        Sid    = "SQSConsumeMessages"
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:ChangeMessageVisibility",
          "sqs:GetQueueAttributes"
        ]
        Resource = [var.sqs_queue_arn, var.sqs_dlq_arn]
      },
      # Textract — analyze expense documents
      {
        Sid      = "TextractAnalyzeExpense"
        Effect   = "Allow"
        Action   = ["textract:AnalyzeExpense"]
        Resource = ["*"]
      },
      # Bedrock — invoke Claude 3.5 Sonnet and Titan Embeddings V2
      {
        Sid    = "BedrockInvokeModels"
        Effect = "Allow"
        Action = [
          "bedrock:InvokeModel",
          "bedrock:InvokeModelWithResponseStream"
        ]
        Resource = [
          "arn:aws:bedrock:${var.aws_region}::foundation-model/anthropic.claude-3-5-sonnet-20241022-v2:0",
          "arn:aws:bedrock:${var.aws_region}::foundation-model/amazon.titan-embed-text-v2:0",
          "arn:aws:bedrock:${var.aws_region}::foundation-model/cohere.rerank-v3-5:0"
        ]
      },
      # OpenSearch — read/write
      {
        Sid    = "OpenSearchAccess"
        Effect = "Allow"
        Action = ["aoss:APIAccessAll"]
        Resource = [var.opensearch_collection_arn]
      },
      # Step Functions — send task success/failure callback
      {
        Sid    = "StepFunctionsCallback"
        Effect = "Allow"
        Action = [
          "states:SendTaskSuccess",
          "states:SendTaskFailure",
          "states:SendTaskHeartbeat",
          "states:StartExecution"
        ]
        Resource = [
          "arn:aws:states:${var.aws_region}:${var.aws_account_id}:stateMachine:${var.prefix}-approval-workflow"
        ]
      },
      # Secrets Manager — read
      {
        Sid    = "SecretsManagerRead"
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue",
          "secretsmanager:DescribeSecret"
        ]
        Resource = [
          "arn:aws:secretsmanager:${var.aws_region}:${var.aws_account_id}:secret:${var.prefix}/*"
        ]
      },
      # Parameter Store — read
      {
        Sid    = "ParameterStoreRead"
        Effect = "Allow"
        Action = [
          "ssm:GetParameter",
          "ssm:GetParameters",
          "ssm:GetParametersByPath"
        ]
        Resource = [
          "arn:aws:ssm:${var.aws_region}:${var.aws_account_id}:parameter/${var.prefix}/*"
        ]
      },
      # CloudWatch — logs, metrics, X-Ray
      {
        Sid    = "CloudWatchLogs"
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents",
          "logs:DescribeLogStreams"
        ]
        Resource = [
          "arn:aws:logs:${var.aws_region}:${var.aws_account_id}:log-group:/invoiceiq/*"
        ]
      },
      {
        Sid    = "CloudWatchMetrics"
        Effect = "Allow"
        Action = ["cloudwatch:PutMetricData"]
        Resource = ["*"]
      },
      {
        Sid    = "XRayAccess"
        Effect = "Allow"
        Action = [
          "xray:PutTraceSegments",
          "xray:PutTelemetryRecords"
        ]
        Resource = ["*"]
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "worker_task_policy" {
  role       = aws_iam_role.worker_task.name
  policy_arn = aws_iam_policy.worker_task_policy.arn
}
