output "collection_endpoint" {
  description = "HTTPS endpoint for the OpenSearch Serverless collection."
  value       = aws_opensearchserverless_collection.vectors.collection_endpoint
}

output "collection_arn" {
  value = aws_opensearchserverless_collection.vectors.arn
}

output "collection_id" {
  value = aws_opensearchserverless_collection.vectors.id
}
