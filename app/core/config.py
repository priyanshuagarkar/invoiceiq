from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ────────────────────────────────────────────────────────────
    app_name: str = "InvoiceIQ"
    app_version: str = "1.0.0"
    environment: str = Field(default="development")
    debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    # ── AWS Core ───────────────────────────────────────────────────────────────
    aws_region: str = Field(default="us-east-1")
    aws_account_id: str = Field(default="")
    # Set to http://localhost:4566 for LocalStack; leave empty for real AWS
    aws_endpoint_url: str | None = Field(default=None)

    # ── DynamoDB Tables ────────────────────────────────────────────────────────
    dynamodb_invoices_table: str = Field(default="invoiceiq-invoices-dev")
    dynamodb_approvals_table: str = Field(default="invoiceiq-approvals-dev")
    dynamodb_vendors_table: str = Field(default="invoiceiq-vendors-dev")
    dynamodb_pos_table: str = Field(default="invoiceiq-pos-dev")
    dynamodb_events_table: str = Field(default="invoiceiq-events-dev")

    # ── S3 Buckets ─────────────────────────────────────────────────────────────
    s3_invoices_raw_bucket: str = Field(default="invoiceiq-invoices-raw-dev")
    s3_invoices_processed_bucket: str = Field(default="invoiceiq-invoices-processed-dev")

    # ── SQS ───────────────────────────────────────────────────────────────────
    sqs_invoice_processing_queue_url: str = Field(default="")
    sqs_invoice_processing_dlq_url: str = Field(default="")

    # ── OpenSearch ─────────────────────────────────────────────────────────────
    opensearch_endpoint: str = Field(default="")
    opensearch_index: str = Field(default="invoiceiq-vectors-dev")

    # ── Amazon Bedrock ─────────────────────────────────────────────────────────
    bedrock_extraction_model_id: str = Field(
        default="us.anthropic.claude-sonnet-4-6-20250514-v1:0"
    )
    bedrock_embedding_model_id: str = Field(default="amazon.titan-embed-text-v2:0")

    # ── Amazon Cognito ─────────────────────────────────────────────────────────
    cognito_user_pool_id: str = Field(default="")
    cognito_client_id: str = Field(default="")
    cognito_region: str = Field(default="us-east-1")

    # ── Step Functions ─────────────────────────────────────────────────────────
    step_functions_approval_arn: str = Field(default="")

    # ── SNS ───────────────────────────────────────────────────────────────────
    sns_approval_topic_arn: str = Field(default="")

    # ── ERP Integration ────────────────────────────────────────────────────────
    erp_webhook_secret_name: str = Field(default="invoiceiq/dev/erp/webhook_api_key")

    # ── Approval Thresholds ───────────────────────────────────────────────────
    approval_auto_threshold: float = Field(default=500.0)
    approval_manager_threshold: float = Field(default=5000.0)

    # ── Processing Settings ────────────────────────────────────────────────────
    ocr_confidence_minimum: float = Field(default=0.60)
    duplicate_similarity_threshold: float = Field(default=0.92)
    po_tolerance_pct: float = Field(default=2.0)

    # ── CORS ──────────────────────────────────────────────────────────────────
    cors_origins: list[str] = Field(default=["http://localhost:3000"])

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings: Settings = get_settings()
