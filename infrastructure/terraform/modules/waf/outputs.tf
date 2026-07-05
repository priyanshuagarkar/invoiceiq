output "web_acl_arn" {
  description = "ARN of the WAF Web ACL — attach to ALB or CloudFront."
  value       = aws_wafv2_web_acl.api.arn
}

output "web_acl_id" {
  description = "ID of the WAF Web ACL."
  value       = aws_wafv2_web_acl.api.id
}
