# ── Custom Event Bus ──────────────────────────────────────────────────────────

resource "aws_cloudwatch_event_bus" "invoice_events" {
  name = "${var.prefix}-invoice-events"

  tags = {
    Purpose = "InvoiceIQ domain events"
  }
}

# ── S3 Upload → SQS Rule ──────────────────────────────────────────────────────
# EventBridge (default bus) captures S3 ObjectCreated notifications and
# routes them to the processing SQS queue.

resource "aws_cloudwatch_event_rule" "s3_invoice_uploaded" {
  name           = "${var.prefix}-s3-invoice-uploaded"
  description    = "Fires when a new invoice is written to the raw bucket."
  event_bus_name = "default"

  event_pattern = jsonencode({
    source      = ["aws.s3"]
    detail-type = ["Object Created"]
    detail = {
      bucket = { name = [split(":::", var.s3_raw_bucket_arn)[1]] }
    }
  })

  tags = {
    Purpose = "Trigger invoice processing pipeline on S3 upload"
  }
}

resource "aws_cloudwatch_event_target" "s3_to_sqs" {
  rule           = aws_cloudwatch_event_rule.s3_invoice_uploaded.name
  event_bus_name = "default"
  target_id      = "send-to-processing-queue"
  arn            = var.sqs_queue_arn
}

# Allow EventBridge to write to the SQS queue
resource "aws_sqs_queue_policy" "allow_eventbridge" {
  queue_url = var.sqs_queue_url
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "AllowEventBridgeToSendMessages"
      Effect = "Allow"
      Principal = {
        Service = "events.amazonaws.com"
      }
      Action   = "sqs:SendMessage"
      Resource = var.sqs_queue_arn
      Condition = {
        ArnEquals = {
          "aws:SourceArn" = aws_cloudwatch_event_rule.s3_invoice_uploaded.arn
        }
      }
    }]
  })
}

# Enable S3 EventBridge notifications (requires S3 module to apply first)
resource "aws_s3_bucket_notification" "invoice_raw_eventbridge" {
  bucket      = split(":::", var.s3_raw_bucket_arn)[1]
  eventbridge = true
}
