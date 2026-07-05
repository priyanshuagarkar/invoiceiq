# ── Dead-Letter Queue ─────────────────────────────────────────────────────────

resource "aws_sqs_queue" "invoice_processing_dlq" {
  name                      = "${var.prefix}-invoice-processing-dlq"
  message_retention_seconds = 1209600 # 14 days
  sqs_managed_sse_enabled   = true

  tags = {
    Purpose = "Dead-letter queue for failed invoice processing messages"
  }
}

# ── Processing Queue ──────────────────────────────────────────────────────────

resource "aws_sqs_queue" "invoice_processing" {
  name                       = "${var.prefix}-invoice-processing"
  visibility_timeout_seconds = 900 # matches LangGraph max pipeline execution time
  message_retention_seconds  = 86400 # 1 day — pipeline completes or DLQ
  receive_wait_time_seconds  = 20    # long polling reduces empty receives
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.invoice_processing_dlq.arn
    maxReceiveCount     = 3 # 3 attempts before moving to DLQ
  })

  tags = {
    Purpose = "Invoice processing pipeline trigger queue"
  }
}

# Deny non-TLS access to both queues
resource "aws_sqs_queue_policy" "invoice_processing_deny_http" {
  queue_url = aws_sqs_queue.invoice_processing.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyNonTLS"
      Effect    = "Deny"
      Principal = "*"
      Action    = "sqs:*"
      Resource  = aws_sqs_queue.invoice_processing.arn
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}

resource "aws_sqs_queue_policy" "invoice_processing_dlq_deny_http" {
  queue_url = aws_sqs_queue.invoice_processing_dlq.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyNonTLS"
      Effect    = "Deny"
      Principal = "*"
      Action    = "sqs:*"
      Resource  = aws_sqs_queue.invoice_processing_dlq.arn
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}
