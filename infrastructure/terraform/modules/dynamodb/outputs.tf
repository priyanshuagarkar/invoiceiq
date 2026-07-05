output "invoices_table_name" {
  value = aws_dynamodb_table.invoices.name
}

output "invoices_table_arn" {
  value = aws_dynamodb_table.invoices.arn
}

output "approvals_table_name" {
  value = aws_dynamodb_table.approvals.name
}

output "vendors_table_name" {
  value = aws_dynamodb_table.vendors.name
}

output "pos_table_name" {
  value = aws_dynamodb_table.pos.name
}

output "events_table_name" {
  value = aws_dynamodb_table.events.name
}

output "all_table_arns" {
  description = "ARNs of all tables and their GSIs — used to build IAM policies."
  value = [
    aws_dynamodb_table.invoices.arn,
    "${aws_dynamodb_table.invoices.arn}/index/*",
    aws_dynamodb_table.approvals.arn,
    "${aws_dynamodb_table.approvals.arn}/index/*",
    aws_dynamodb_table.vendors.arn,
    "${aws_dynamodb_table.vendors.arn}/index/*",
    aws_dynamodb_table.pos.arn,
    "${aws_dynamodb_table.pos.arn}/index/*",
    aws_dynamodb_table.events.arn,
    "${aws_dynamodb_table.events.arn}/index/*",
  ]
}
