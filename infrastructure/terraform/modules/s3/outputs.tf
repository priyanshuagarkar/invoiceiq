output "invoices_raw_bucket_name" {
  value = aws_s3_bucket.invoices_raw.bucket
}

output "invoices_raw_bucket_arn" {
  value = aws_s3_bucket.invoices_raw.arn
}

output "invoices_processed_bucket_name" {
  value = aws_s3_bucket.invoices_processed.bucket
}

output "invoices_processed_bucket_arn" {
  value = aws_s3_bucket.invoices_processed.arn
}

output "frontend_spa_bucket_name" {
  value = aws_s3_bucket.frontend_spa.bucket
}
