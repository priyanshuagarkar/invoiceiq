"""
Invoice service — business logic for invoice submission and retrieval.

Business rules live here, not in the router. The service:
  1. Validates the file.
  2. Writes the raw document to S3.
  3. Creates the DynamoDB record.
  4. Enqueues an SQS message to trigger the LangGraph pipeline.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.exceptions import ConflictError
from app.core.logging import get_logger
from app.repositories.document_repository import DocumentRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import (
    InvoiceListItem,
    InvoiceListResponse,
    InvoiceProcessingMessage,
    InvoiceRecord,
    InvoiceResponse,
    InvoiceStatus,
    InvoiceUploadResponse,
)

logger = get_logger(__name__)


def _sanitize_filename(filename: str) -> str:
    """
    Strip path components and replace unsafe characters.
    Preserves the file extension, keeps alphanumerics, dots, hyphens, underscores.
    """
    basename = re.sub(r"[/\\]", "", filename)  # no path traversal
    safe = re.sub(r"[^\w.\-]", "_", basename)
    return safe[:200]  # cap length


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class InvoiceService:
    """
    Orchestrates invoice ingestion and retrieval.
    Depends on repositories and the SQS client — no direct AWS SDK calls.
    """

    def __init__(
        self,
        invoice_repo: InvoiceRepository,
        document_repo: DocumentRepository,
        sqs_client: Any,
        queue_url: str,
    ) -> None:
        self._invoice_repo = invoice_repo
        self._document_repo = document_repo
        self._sqs = sqs_client
        self._queue_url = queue_url

    async def submit_invoice(
        self,
        *,
        tenant_id: str,
        user_id: str,
        filename: str,
        content: bytes,
        content_type: str,
        correlation_id: str,
    ) -> InvoiceUploadResponse:
        """
        Validate, store, and enqueue a new invoice for processing.
        Returns immediately with 202 — processing happens asynchronously.
        """
        # 1. Validate before touching any external service
        DocumentRepository.validate_file_type(content_type)
        DocumentRepository.validate_file_size(len(content))

        invoice_id = str(uuid.uuid4())
        submitted_at = _now_iso()
        safe_filename = _sanitize_filename(filename)

        # 2. Upload raw document to S3
        s3_raw_key = self._document_repo.upload_raw(
            tenant_id=tenant_id,
            invoice_id=invoice_id,
            filename=safe_filename,
            content=content,
            content_type=content_type,
        )

        # 3. Create initial DynamoDB record
        record = InvoiceRecord(
            invoice_id=invoice_id,
            tenant_id=tenant_id,
            status=InvoiceStatus.SUBMITTED,
            submitted_by=user_id,
            submitted_at=submitted_at,
            updated_at=submitted_at,
            original_filename=safe_filename,
            s3_raw_key=s3_raw_key,
            file_size_bytes=len(content),
            content_type=content_type,
        )
        self._invoice_repo.create(record)

        # 4. Enqueue SQS message to trigger LangGraph pipeline
        message = InvoiceProcessingMessage(
            invoice_id=invoice_id,
            tenant_id=tenant_id,
            s3_raw_key=s3_raw_key,
            original_filename=safe_filename,
            content_type=content_type,
            submitted_at=submitted_at,
            correlation_id=correlation_id,
        )
        self._sqs.send_message(
            QueueUrl=self._queue_url,
            MessageBody=json.dumps(message.model_dump()),
        )

        logger.info(
            "invoice_submitted",
            invoice_id=invoice_id,
            tenant_id=tenant_id,
            filename=safe_filename,
            size_bytes=len(content),
            content_type=content_type,
        )

        return InvoiceUploadResponse(
            invoice_id=invoice_id,
            status=InvoiceStatus.SUBMITTED,
            submitted_at=submitted_at,
            status_url=f"/api/v1/invoices/{invoice_id}",
        )

    def get_invoice(self, tenant_id: str, invoice_id: str) -> InvoiceResponse:
        """Return the full invoice detail for a given tenant + invoice."""
        record = self._invoice_repo.get_by_id(tenant_id, invoice_id)
        return InvoiceResponse(
            invoice_id=record.invoice_id,
            tenant_id=record.tenant_id,
            status=record.status,
            submitted_at=record.submitted_at,
            updated_at=record.updated_at,
            original_filename=record.original_filename,
            file_size_bytes=record.file_size_bytes,
            ocr_confidence=record.ocr_confidence,
            vendor_name=record.vendor_name,
            vendor_id=record.vendor_id,
            invoice_number=record.invoice_number,
            invoice_date=record.invoice_date,
            due_date=record.due_date,
            total_amount=record.total_amount,
            currency=record.currency,
            po_number=record.po_number,
            line_items=record.line_items,
            validation_result=record.validation_result,
            failed_rules=record.failed_rules,
            duplicate_result=record.duplicate_result,
            po_match_result=record.po_match_result,
            approval_decision=record.approval_decision,
            processing_summary=record.processing_summary,
            error_message=record.error_message,
        )

    def list_invoices(
        self,
        tenant_id: str,
        status: InvoiceStatus | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> InvoiceListResponse:
        items, next_cursor = self._invoice_repo.list(
            tenant_id=tenant_id,
            status=status,
            limit=limit,
            cursor=cursor,
        )
        return InvoiceListResponse(
            items=items,
            count=len(items),
            next_cursor=next_cursor,
        )

    def delete_invoice(self, tenant_id: str, invoice_id: str) -> None:
        """
        Soft-delete an invoice by setting deleted_at.

        Raises ConflictError for PROCESSED or APPROVED invoices — those
        represent completed financial records that must be retained for audit.
        """
        _NON_DELETABLE = {InvoiceStatus.PROCESSED, InvoiceStatus.APPROVED}
        record = self._invoice_repo.get_by_id(tenant_id, invoice_id)
        if record.status in _NON_DELETABLE:
            raise ConflictError(
                f"Cannot delete a {record.status.value} invoice. "
                "Processed and approved invoices are retained for audit."
            )
        self._invoice_repo.soft_delete(tenant_id, invoice_id)
        logger.info(
            "invoice_deleted",
            invoice_id=invoice_id,
            tenant_id=tenant_id,
            prior_status=record.status.value,
        )
