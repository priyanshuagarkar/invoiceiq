"""
OCR Node — first node in the LangGraph invoice processing pipeline.

Responsibilities:
  1. Download nothing — Textract reads directly from S3.
  2. Call Textract AnalyzeExpense on the raw invoice document.
  3. Flatten the response into normalised fields.
  4. Compute a minimum confidence score across all key summary fields.
  5. If confidence < threshold → transition to OCR_FAILED.
  6. Update InvoiceGraphState with OCR results.
  7. Update DynamoDB invoice status to OCR_IN_PROGRESS → EXTRACTING (or OCR_FAILED).
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.core.config import settings
from app.core.exceptions import OCRExtractionError
from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus
from ai.clients.textract_client import TextractClient
from ai.graph.state import InvoiceGraphState

logger = get_logger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ocr_node(
    state: InvoiceGraphState,
    *,
    textract_client: TextractClient,
    invoice_repo: InvoiceRepository,
) -> InvoiceGraphState:
    """
    LangGraph node function.

    Receives the current graph state, runs Textract, returns a partial
    state dict with only the fields this node updates.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    s3_key = state["s3_raw_key"]

    logger.info(
        "ocr_node_start",
        invoice_id=invoice_id,
        tenant_id=tenant_id,
        s3_key=s3_key,
    )

    # ── Update status: OCR_IN_PROGRESS ────────────────────────────────────────
    invoice_repo.update_status(
        tenant_id=tenant_id,
        invoice_id=invoice_id,
        new_status=InvoiceStatus.OCR_IN_PROGRESS,
    )

    # ── Call Textract ─────────────────────────────────────────────────────────
    try:
        textract_response = textract_client.analyze_expense(
            s3_bucket=settings.s3_invoices_raw_bucket,
            s3_key=s3_key,
        )
    except Exception as exc:
        logger.error(
            "ocr_node_textract_failed",
            invoice_id=invoice_id,
            error=str(exc),
        )
        invoice_repo.update_status(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            new_status=InvoiceStatus.OCR_FAILED,
            extra_attrs={"error_message": str(exc)},
        )
        return {
            **state,
            "current_node": "ocr_node",
            "error": str(exc),
            "error_node": "ocr_node",
            "textract_response": None,
            "textract_fields": None,
            "ocr_confidence": 0.0,
        }

    # ── Extract and flatten fields ─────────────────────────────────────────────
    fields, min_confidence = TextractClient.extract_fields(textract_response)

    logger.info(
        "ocr_node_fields_extracted",
        invoice_id=invoice_id,
        field_count=len(fields),
        min_confidence=min_confidence,
    )

    # ── Confidence gate ────────────────────────────────────────────────────────
    threshold = settings.ocr_confidence_minimum
    if min_confidence < threshold:
        msg = (
            f"OCR confidence {min_confidence:.2%} is below the minimum "
            f"threshold {threshold:.2%}. The document may be too low quality "
            "to extract reliably."
        )
        logger.warning(
            "ocr_node_low_confidence",
            invoice_id=invoice_id,
            min_confidence=min_confidence,
            threshold=threshold,
        )
        invoice_repo.update_status(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            new_status=InvoiceStatus.OCR_FAILED,
            extra_attrs={
                "ocr_confidence": min_confidence,
                "error_message": msg,
            },
        )
        return {
            **state,
            "current_node": "ocr_node",
            "textract_response": textract_response,
            "textract_fields": fields,
            "ocr_confidence": min_confidence,
            "error": msg,
            "error_node": "ocr_node",
        }

    # ── Success → advance to EXTRACTING ──────────────────────────────────────
    invoice_repo.update_status(
        tenant_id=tenant_id,
        invoice_id=invoice_id,
        new_status=InvoiceStatus.EXTRACTING,
        extra_attrs={"ocr_confidence": min_confidence},
    )

    logger.info(
        "ocr_node_complete",
        invoice_id=invoice_id,
        min_confidence=min_confidence,
        field_count=len(fields),
    )

    return {
        **state,
        "current_node": "ocr_node",
        "textract_response": textract_response,
        "textract_fields": fields,
        "ocr_confidence": min_confidence,
        "error": None,
    }
