"""
InvoiceGraphState — the single shared state object that flows through
every node in the LangGraph processing pipeline.

Design principles:
- TypedDict so LangGraph can serialise/deserialise cleanly to JSON.
- Every field is Optional with a sensible default so nodes can be
  developed and tested independently.
- Reducer: LangGraph uses dict merging by default. Nodes return only
  the fields they update, keeping the rest of the state intact.
"""

from __future__ import annotations

from typing import Any, TypedDict


class TextractField(TypedDict):
    label: str
    value: str
    confidence: float


class LineItemState(TypedDict):
    description: str
    quantity: float | None
    unit_price: float | None
    amount: float
    gl_code: str | None
    po_line_number: str | None


class ValidationResultState(TypedDict):
    passed: bool
    failed_rules: list[str]
    warnings: list[str]
    explanation: str | None


class DuplicateResultState(TypedDict):
    is_duplicate: bool
    detection_stage: str | None
    duplicate_invoice_id: str | None
    similarity_score: float | None


class POMatchResultState(TypedDict):
    matched: bool
    po_number: str | None
    tolerance_exceptions: list[dict[str, Any]]
    total_variance_pct: float | None
    explanation: str | None


class InvoiceGraphState(TypedDict, total=False):
    """
    Shared mutable state passed through all 8 LangGraph nodes.

    Fields are populated progressively:
      OCR → Extraction → Validation → Duplicate → PO Match →
      Approval Router → Human Review → ERP Writer
    """

    # ── Identity ──────────────────────────────────────────────────────────────
    invoice_id: str
    tenant_id: str
    correlation_id: str

    # ── Input Document ────────────────────────────────────────────────────────
    s3_raw_key: str
    original_filename: str
    content_type: str

    # ── OCR Node output ───────────────────────────────────────────────────────
    # Raw Textract AnalyzeExpense response (large — not stored to DynamoDB)
    textract_response: dict[str, Any] | None
    # Flattened form fields extracted from Textract
    textract_fields: list[TextractField] | None
    # Overall confidence score (min confidence across key fields)
    ocr_confidence: float | None

    # ── Extraction Agent output ────────────────────────────────────────────────
    # Structured invoice fields extracted by Claude
    extracted_invoice: dict[str, Any] | None
    # Confidence self-reported by the LLM (0.0–1.0)
    extraction_confidence: float | None
    # Number of correction-prompt retries consumed
    extraction_retry_count: int

    # ── Validation Agent output ────────────────────────────────────────────────
    validation_result: ValidationResultState | None
    failed_rules: list[str]
    warnings: list[str]

    # ── RAG context ───────────────────────────────────────────────────────────
    # Retrieved by vendor_rag and po_rag nodes (run in parallel)
    vendor_record: dict[str, Any] | None
    po_record: dict[str, Any] | None

    # ── Duplicate Detection output ─────────────────────────────────────────────
    duplicate_result: DuplicateResultState | None

    # ── PO Matcher output ─────────────────────────────────────────────────────
    po_match_result: POMatchResultState | None

    # ── Approval Router output ────────────────────────────────────────────────
    # "AUTO_APPROVE" | "MANAGER_REVIEW" | "CFO_REVIEW" | "EXCEPTION_QUEUE" | "REJECT"
    approval_decision: str | None
    routing_reason: str | None

    # ── Human Review output ───────────────────────────────────────────────────
    # Step Functions task token written here before the graph pauses
    approval_task_token: str | None
    # Populated on graph resume: "approved" | "rejected"
    approval_action: str | None
    # User who took the approval action
    approved_by: str | None
    approved_at: str | None
    rejection_reason: str | None

    # ── ERP Writer output ─────────────────────────────────────────────────────
    erp_payload: dict[str, Any] | None
    processing_summary: str | None
    erp_posted_at: str | None

    # ── Error tracking ────────────────────────────────────────────────────────
    error: str | None
    error_node: str | None

    # ── Pipeline metadata ─────────────────────────────────────────────────────
    current_node: str
    pipeline_start_at: str | None
    pipeline_end_at: str | None
