variable "prefix" {
  description = "Resource name prefix (e.g. invoiceiq-dev)."
  type        = string
}

variable "rate_limit_per_5min" {
  description = "Maximum requests per IP per 5 minutes before WAF rate-limits."
  type        = number
  default     = 1000
}
