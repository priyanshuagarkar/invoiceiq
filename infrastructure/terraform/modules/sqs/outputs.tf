output "processing_queue_url" {
  value = aws_sqs_queue.invoice_processing.url
}

output "processing_queue_arn" {
  value = aws_sqs_queue.invoice_processing.arn
}

output "dlq_url" {
  value = aws_sqs_queue.invoice_processing_dlq.url
}

output "dlq_arn" {
  value = aws_sqs_queue.invoice_processing_dlq.arn
}
