# ── WAF Web ACL ───────────────────────────────────────────────────────────────
# Protects the API with AWS managed rule sets + custom rate limiting.
# Scope REGIONAL — attach to ALB; use CLOUDFRONT for CloudFront distributions.

resource "aws_wafv2_web_acl" "api" {
  name  = "${var.prefix}-api-waf"
  scope = "REGIONAL"

  default_action {
    allow {}
  }

  # ── Rate Limiting ──────────────────────────────────────────────────────────
  rule {
    name     = "RateLimitPerIP"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = var.rate_limit_per_5min
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.prefix}-RateLimitPerIP"
      sampled_requests_enabled   = true
    }
  }

  # ── AWS Managed — Core Rule Set ───────────────────────────────────────────
  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 2

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.prefix}-CommonRuleSet"
      sampled_requests_enabled   = true
    }
  }

  # ── AWS Managed — SQL Injection ───────────────────────────────────────────
  rule {
    name     = "AWSManagedRulesSQLiRuleSet"
    priority = 3

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesSQLiRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.prefix}-SQLiRuleSet"
      sampled_requests_enabled   = true
    }
  }

  # ── AWS Managed — Known Bad Inputs ────────────────────────────────────────
  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 4

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.prefix}-KnownBadInputs"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.prefix}-WebACL"
    sampled_requests_enabled   = true
  }

  tags = {
    Purpose = "Protect InvoiceIQ API from common web attacks"
  }
}
