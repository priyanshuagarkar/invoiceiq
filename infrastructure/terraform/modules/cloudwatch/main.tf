# ── SNS Topic for Alarms ──────────────────────────────────────────────────────

resource "aws_sns_topic" "alarms" {
  name = "${var.prefix}-alarms"

  tags = {
    Purpose = "CloudWatch alarm notifications"
  }
}

resource "aws_sns_topic_subscription" "alarm_email" {
  count     = var.alarm_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.alarms.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}

# ── Log Groups ────────────────────────────────────────────────────────────────

resource "aws_cloudwatch_log_group" "api" {
  name              = "/invoiceiq/${var.environment}/api"
  retention_in_days = 30

  tags = {
    Purpose = "InvoiceIQ API structured logs"
  }
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/invoiceiq/${var.environment}/worker"
  retention_in_days = 30

  tags = {
    Purpose = "InvoiceIQ worker structured logs"
  }
}

# ── Metric Filters ────────────────────────────────────────────────────────────

resource "aws_cloudwatch_log_metric_filter" "api_errors" {
  name           = "${var.prefix}-api-errors"
  log_group_name = aws_cloudwatch_log_group.api.name
  pattern        = "{ $.level = \"error\" }"

  metric_transformation {
    name      = "APIErrors"
    namespace = "InvoiceIQ/API"
    value     = "1"
    unit      = "Count"
  }
}

resource "aws_cloudwatch_log_metric_filter" "processing_failures" {
  name           = "${var.prefix}-processing-failures"
  log_group_name = aws_cloudwatch_log_group.worker.name
  pattern        = "{ $.event = \"invoice_processing_failed\" }"

  metric_transformation {
    name      = "ProcessingFailures"
    namespace = "InvoiceIQ/Processing"
    value     = "1"
    unit      = "Count"
  }
}

# ── Alarms ────────────────────────────────────────────────────────────────────

resource "aws_cloudwatch_metric_alarm" "high_api_error_rate" {
  alarm_name          = "${var.prefix}-HighAPIErrorRate"
  alarm_description   = "API error rate exceeded ${var.error_rate_threshold}% over 5 minutes."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "APIErrors"
  namespace           = "InvoiceIQ/API"
  period              = 300
  statistic           = "Sum"
  threshold           = var.error_rate_threshold
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]
  ok_actions          = [aws_sns_topic.alarms.arn]

  tags = { Purpose = "Alert on high API error rate" }
}

resource "aws_cloudwatch_metric_alarm" "sqs_queue_backlog" {
  alarm_name          = "${var.prefix}-SQSQueueBacklog"
  alarm_description   = "Invoice processing queue depth exceeded ${var.sqs_backlog_threshold} messages."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Maximum"
  threshold           = var.sqs_backlog_threshold
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]

  dimensions = {
    QueueName = var.sqs_queue_name
  }

  tags = { Purpose = "Alert on SQS processing backlog" }
}

resource "aws_cloudwatch_metric_alarm" "dlq_messages" {
  alarm_name          = "${var.prefix}-DLQMessagesPresent"
  alarm_description   = "Messages appeared in the Dead Letter Queue — requires investigation."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "ApproximateNumberOfMessagesVisible"
  namespace           = "AWS/SQS"
  period              = 60
  statistic           = "Sum"
  threshold           = 0
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]

  dimensions = {
    QueueName = var.sqs_dlq_name
  }

  tags = { Purpose = "Alert when any message lands in DLQ" }
}

resource "aws_cloudwatch_metric_alarm" "processing_failures" {
  alarm_name          = "${var.prefix}-ProcessingFailureSpike"
  alarm_description   = "Invoice processing failure rate is elevated."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "ProcessingFailures"
  namespace           = "InvoiceIQ/Processing"
  period              = 300
  statistic           = "Sum"
  threshold           = 5
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]

  tags = { Purpose = "Alert on invoice processing failure spike" }
}

resource "aws_cloudwatch_metric_alarm" "bedrock_throttling" {
  alarm_name          = "${var.prefix}-BedrockThrottlingHigh"
  alarm_description   = "Bedrock invocation errors are high — possible throttling."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "InvocationErrors"
  namespace           = "InvoiceIQ/AI"
  period              = 300
  statistic           = "Sum"
  threshold           = var.bedrock_throttle_threshold
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms.arn]

  tags = { Purpose = "Alert on Bedrock throttling" }
}

# ── Operations Dashboard ──────────────────────────────────────────────────────

resource "aws_cloudwatch_dashboard" "operations" {
  dashboard_name = "${var.prefix}-Operations"

  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 8
        height = 6
        properties = {
          title  = "API Request Latency (ms)"
          period = 300
          stat   = "p99"
          metrics = [[
            "InvoiceIQ/API", "RequestLatency",
            "Environment", var.environment
          ]]
          view  = "timeSeries"
          yAxis = { left = { min = 0 } }
        }
      },
      {
        type   = "metric"
        x      = 8
        y      = 0
        width  = 8
        height = 6
        properties = {
          title  = "API Errors"
          period = 300
          stat   = "Sum"
          metrics = [[
            "InvoiceIQ/API", "ErrorCount",
            "Environment", var.environment
          ]]
          view = "timeSeries"
        }
      },
      {
        type   = "metric"
        x      = 16
        y      = 0
        width  = 8
        height = 6
        properties = {
          title  = "SQS Queue Depth"
          period = 60
          stat   = "Maximum"
          metrics = [
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible",
              "QueueName", var.sqs_queue_name],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible",
              "QueueName", var.sqs_dlq_name]
          ]
          view = "timeSeries"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 6
        width  = 8
        height = 6
        properties = {
          title  = "Bedrock Invocations"
          period = 300
          stat   = "Sum"
          metrics = [
            ["InvoiceIQ/AI", "InvocationCount", "Environment", var.environment],
            ["InvoiceIQ/AI", "InvocationErrors", "Environment", var.environment]
          ]
          view = "timeSeries"
        }
      },
      {
        type   = "metric"
        x      = 8
        y      = 6
        width  = 8
        height = 6
        properties = {
          title  = "Bedrock Latency (ms)"
          period = 300
          stat   = "p95"
          metrics = [[
            "InvoiceIQ/AI", "InvocationLatency",
            "Environment", var.environment
          ]]
          view = "timeSeries"
        }
      },
      {
        type   = "metric"
        x      = 16
        y      = 6
        width  = 8
        height = 6
        properties = {
          title  = "AI Cost (USD)"
          period = 3600
          stat   = "Sum"
          metrics = [[
            "InvoiceIQ/AI", "CostUSD",
            "Environment", var.environment
          ]]
          view = "timeSeries"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 12
        width  = 12
        height = 6
        properties = {
          title  = "Invoice Processing Status Transitions"
          period = 300
          stat   = "Sum"
          metrics = [[
            "InvoiceIQ/Processing", "StatusTransition",
            "Environment", var.environment
          ]]
          view = "timeSeries"
        }
      },
      {
        type   = "alarm"
        x      = 12
        y      = 12
        width  = 12
        height = 6
        properties = {
          title = "Active Alarms"
          alarms = [
            aws_cloudwatch_metric_alarm.high_api_error_rate.arn,
            aws_cloudwatch_metric_alarm.sqs_queue_backlog.arn,
            aws_cloudwatch_metric_alarm.dlq_messages.arn,
            aws_cloudwatch_metric_alarm.processing_failures.arn,
            aws_cloudwatch_metric_alarm.bedrock_throttling.arn,
          ]
        }
      }
    ]
  })
}
