output "event_bus_name" {
  value = aws_cloudwatch_event_bus.invoice_events.name
}

output "event_bus_arn" {
  value = aws_cloudwatch_event_bus.invoice_events.arn
}

output "s3_upload_rule_arn" {
  value = aws_cloudwatch_event_rule.s3_invoice_uploaded.arn
}
