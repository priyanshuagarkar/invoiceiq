"""
Invoice Pydantic schemas.

Separation of concerns:
  - InvoiceRecord  — internal domain model, maps 1:1 to DynamoDB attributes
  - InvoiceUploadResponse — API response after a successful upload (202)
  - InvoiceResponse  — full invoice detail returned by GET /invoices/{id}
  - InvoiceListResponse — paginated list response

Pydantic v2 is used throughout. All datetime strings are ISO 8601 UTC.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ── Status Enum ───────────────────────────────────────────────────────────────


class InvoiceStatus(str, Enum):
    SUBMITTED = "SUBMITTED"
    OCR_IN_PROGRESS = "OCR_IN_PROGRESS"
    OCR_FAILED = "OCR_FAILED"
    EXTRACTING = "EXTRACTING"
    VALIDATING = "VALIDATING"
    DUPLICATE_DETECTED = "DUPLICATE_DETECTED"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"

    @property
    def is_terminal(self) -> bool:
        return self in (
            InvoiceStatus.PROCESSED,
            InvoiceStatus.REJECTED,
            InvoiceStatus.FAILED,
            InvoiceStatus.DUPLICATE_DETECTED,
            InvoiceStatus.OCR_FAILED,
        )


# ── Allowed State Transitions ─────────────────────────────────────────────────

ALLOWED_TRANSITIONS: dict[InvoiceStatus, set[InvoiceStatus]] = {
    InvoiceStatus.SUBMITTED: {InvoiceStatus.OCR_IN_PROGRESS, InvoiceStatus.FAILED},
    InvoiceStatus.OCR_IN_PROGRESS: {
        InvoiceStatus.EXTRACTING,
        InvoiceStatus.OCR_FAILED,
        InvoiceStatus.FAILED,
    },
    InvoiceStatus.OCR_FAILED: {InvoiceStatus.FAILED},
    InvoiceStatus.EXTRACTING: {InvoiceStatus.VALIDATING, InvoiceStatus.FAILED},
    InvoiceStatus.VALIDATING: {
        InvoiceStatus.DUPLICATE_DETECTED,
        InvoiceStatus.PENDING_APPROVAL,
        InvoiceStatus.APPROVED,
        InvoiceStatus.REJECTED,
        InvoiceStatus.FAILED,
    },
    InvoiceStatus.DUPLICATE_DETECTED: set(),
    InvoiceStatus.PENDING_APPROVAL: {
        InvoiceStatus.APPROVED,
        InvoiceStatus.REJECTED,
        InvoiceStatus.FAILED,
    },
    InvoiceStatus.APPROVED: {InvoiceStatus.PROCESSED, InvoiceStatus.FAILED},
    InvoiceStatus.REJECTED: set(),
    InvoiceStatus.PROCESSED: set(),
    InvoiceStatus.FAILED: set(),
}


# ── Line Item ─────────────────────────────────────────────────────────────────


class LineItem(BaseModel):
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float
    gl_code: str | None = None
    po_line_number: str | None = None


# ── Validation Result ─────────────────────────────────────────────────────────


class ValidationResult(BaseModel):
    passed: bool
    failed_rules: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    explanation: str | None = None


# ── Duplicate Result ──────────────────────────────────────────────────────────


class DuplicateResult(BaseModel):
    is_duplicate: bool
    detection_stage: str | None = None  # "exact_match" | "vector_similarity" | "metadata_rule"
    duplicate_invoice_id: str | None = None
    similarity_score: float | None = None


# ── PO Match Result ───────────────────────────────────────────────────────────


class POMatchResult(BaseModel):
    matched: bool
    po_number: str | None = None
    tolerance_exceptions: list[dict[str, Any]] = Field(default_factory=list)
    total_variance_pct: float | None = None
    explanation: str | None = None


# ── Extracted Invoice ─────────────────────────────────────────────────────────


class InvoiceExtraction(BaseModel):
    vendor_name: str | None = None
    vendor_address: str | None = None
    vendor_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None  # ISO 8601
    due_date: str | None = None  # ISO 8601
    po_number: str | None = None
    currency: str | None = None  # ISO 4217
    subtotal: float | None = None
    tax_amount: float | None = None
    total_amount: float | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    notes: str | None = None


# ── Internal Domain Model ─────────────────────────────────────────────────────


class InvoiceRecord(BaseModel):
    """Maps to a single DynamoDB item in the invoices table."""

    invoice_id: str
    tenant_id: str
    status: InvoiceStatus
    submitted_by: str  # user_id
    submitted_at: str  # ISO 8601
    updated_at: str  # ISO 8601
    original_filename: str
    s3_raw_key: str
    file_size_bytes: int
    content_type: str

    # Populated by OCR node
    ocr_confidence: float | None = None

    # Populated by extraction agent
    vendor_name: str | None = None
    vendor_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    total_amount: float | None = None
    currency: str | None = None
    po_number: str | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    extraction_confidence: float | None = None

    # Populated by validation agent
    validation_result: ValidationResult | None = None
    failed_rules: list[str] = Field(default_factory=list)

    # Populated by duplicate agent
    duplicate_result: DuplicateResult | None = None

    # Populated by PO matcher
    po_match_result: POMatchResult | None = None

    # Populated by approval router
    approval_decision: str | None = None
    routing_reason: str | None = None

    # Populated by ERP writer
    processing_summary: str | None = None
    erp_posted_at: str | None = None

    # Error tracking
    error_message: str | None = None


# ── API Response Schemas ──────────────────────────────────────────────────────


class InvoiceUploadResponse(BaseModel):
    """Returned immediately after upload (202 Accepted)."""

    invoice_id: str
    status: InvoiceStatus
    submitted_at: str
    status_url: str
    message: str = "Invoice accepted for processing."


class InvoiceResponse(BaseModel):
    """Full invoice detail — returned by GET /invoices/{id}."""

    invoice_id: str
    tenant_id: str
    status: InvoiceStatus
    submitted_at: str
    updated_at: str
    original_filename: str
    file_size_bytes: int
    ocr_confidence: float | None = None
    vendor_name: str | None = None
    vendor_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    total_amount: float | None = None
    currency: str | None = None
    po_number: str | None = None
    line_items: list[dict[str, Any]] = Field(default_factory=list)
    validation_result: ValidationResult | None = None
    failed_rules: list[str] = Field(default_factory=list)
    duplicate_result: DuplicateResult | None = None
    po_match_result: POMatchResult | None = None
    approval_decision: str | None = None
    processing_summary: str | None = None
    error_message: str | None = None


class InvoiceListItem(BaseModel):
    invoice_id: str
    status: InvoiceStatus
    submitted_at: str
    updated_at: str
    original_filename: str
    vendor_name: str | None = None
    total_amount: float | None = None
    currency: str | None = None


class InvoiceListResponse(BaseModel):
    items: list[InvoiceListItem]
    count: int
    next_cursor: str | None = None


# ── SQS Message ───────────────────────────────────────────────────────────────


class InvoiceProcessingMessage(BaseModel):
    """Payload written to SQS to trigger the LangGraph pipeline."""

    message_type: str = "process_invoice"
    invoice_id: str
    tenant_id: str
    s3_raw_key: str
    original_filename: str
    content_type: str
    submitted_at: str
    correlation_id: str
