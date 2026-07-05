# ── Terraform State Backend ───────────────────────────────────────────────────
#
# For local development: state is stored locally (no S3 backend).
# For staging/production: uncomment the S3 backend block below and
# provision the state bucket + DynamoDB lock table first using:
#   scripts/bootstrap-terraform-state.sh
#
# ─────────────────────────────────────────────────────────────────────────────

terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }

  # ── Local backend (development) ────────────────────────────────────────────
  # Default: uses local .terraform/terraform.tfstate file.
  # Suitable for solo development. Switch to S3 backend before collaborating.

  # ── S3 backend (staging / production) ─────────────────────────────────────
  # Uncomment and fill in your state bucket name to enable remote state.
  #
  # backend "s3" {
  #   bucket         = "invoiceiq-terraform-state-<your-account-id>"
  #   key            = "infrastructure/terraform.tfstate"
  #   region         = "us-east-1"
  #   encrypt        = true
  #   dynamodb_table = "invoiceiq-terraform-locks"
  # }
}
