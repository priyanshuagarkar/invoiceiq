"""
Unit tests for app/services/invoice_service.py.

Test matrix:
  1. submit_invoice — S3 upload, DynamoDB create, SQS send all called
  2. submit_invoice — unsupported file type raises UnsupportedFileTypeError
  3. submit_invoice — file too large raises FileTooLargeError
  4. get_invoice — delegates to repo and returns InvoiceResponse
  5. list_invoices — delegates to repo and returns InvoiceListResponse
  6. delete_invoice — soft-deletes a PENDING_APPROVAL invoice
  7. delete_invoice on PROCESSED — raises ConflictError (409)
  8. delete_invoice on APPROVED — raises ConflictError (409)
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.exceptions import ConflictError, UnsupportedFileTypeError, FileTooLargeError
from app.schemas.invoice import (
    InvoiceListItem,
    InvoiceRecord,
    InvoiceStatus,
)
from app.services.invoice_service import InvoiceService


# ── Test helpers ──────────────────────────────────────────────────────────────

def _make_service(record=None):
    invoice_repo = MagicMock()
    document_repo = MagicMock()
    sqs = MagicMock()

    if record:
        invoice_repo.get_by_id.return_value = record

    # document_repo.upload_raw returns an S3 key
    document_repo.upload_raw.return_value = "invoices/tenant-abc/inv-001/invoice.pdf"
    # validate methods succeed by default
    document_repo.validate_file_type = MagicMock()
    document_repo.validate_file_size = MagicMock()

    service = InvoiceService(invoice_repo, document_repo, sqs, "http://sqs/queue")
    return service, invoice_repo, document_repo, sqs


def _make_record(status=InvoiceStatus.PENDING_APPROVAL):
    r = MagicMock(spec=InvoiceRecord)
    r.invoice_id = "inv-001"
    r.tenant_id = "tenant-abc"
    r.status = status
    r.submitted_by = "user-001"
    r.submitted_at = "2024-01-15T10:00:00Z"
    r.updated_at = "2024-01-15T10:00:00Z"
    r.original_filename = "invoice.pdf"
    r.s3_raw_key = "invoices/tenant-abc/inv-001/invoice.pdf"
    r.file_size_bytes = 12345
    r.content_type = "application/pdf"
    r.ocr_confidence = 0.95
    r.vendor_name = "Acme Corp"
    r.vendor_id = None
    r.invoice_number = "INV-001"
    r.invoice_date = "2024-01-15"
    r.due_date = None
    r.total_amount = 1080.0
    r.currency = "USD"
    r.po_number = "PO-4412"
    r.line_items = []
    r.extraction_confidence = 0.92
    r.validation_result = None
    r.failed_rules = []
    r.duplicate_result = None
    r.po_match_result = None
    r.approval_decision = "MANAGER_REVIEW"
    r.processing_summary = None
    r.error_message = None
    return r


# ── Test 1: submit_invoice calls S3, DynamoDB, SQS ───────────────────────────

@pytest.mark.asyncio
async def test_submit_invoice_calls_all_dependencies():
    service, invoice_repo, document_repo, sqs = _make_service()

    with patch("app.repositories.document_repository.DocumentRepository.validate_file_type"), \
         patch("app.repositories.document_repository.DocumentRepository.validate_file_size"):
        result = await service.submit_invoice(
            tenant_id="tenant-abc",
            user_id="user-001",
            filename="invoice.pdf",
            content=b"PDF content",
            content_type="application/pdf",
            correlation_id="corr-xyz",
        )

    document_repo.upload_raw.assert_called_once()
    invoice_repo.create.assert_called_once()
    sqs.send_message.assert_called_once()
    assert result.status == InvoiceStatus.SUBMITTED
    assert result.invoice_id != ""


# ── Test 2: unsupported file type ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_submit_invoice_unsupported_type_raises():
    service, *_ = _make_service()

    with patch(
        "app.repositories.document_repository.DocumentRepository.validate_file_type",
        side_effect=UnsupportedFileTypeError("text/plain not allowed"),
    ):
        with pytest.raises(UnsupportedFileTypeError):
            await service.submit_invoice(
                tenant_id="tenant-abc",
                user_id="user-001",
                filename="doc.txt",
                content=b"plain text",
                content_type="text/plain",
                correlation_id="corr-xyz",
            )


# ── Test 3: file too large ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_submit_invoice_too_large_raises():
    service, *_ = _make_service()
    big_content = b"x" * (11 * 1024 * 1024)

    with patch(
        "app.repositories.document_repository.DocumentRepository.validate_file_type"
    ), patch(
        "app.repositories.document_repository.DocumentRepository.validate_file_size",
        side_effect=FileTooLargeError("File too large"),
    ):
        with pytest.raises(FileTooLargeError):
            await service.submit_invoice(
                tenant_id="tenant-abc",
                user_id="user-001",
                filename="huge.pdf",
                content=big_content,
                content_type="application/pdf",
                correlation_id="corr-xyz",
            )


# ── Test 4: get_invoice returns InvoiceResponse ───────────────────────────────

def test_get_invoice_returns_response():
    record = _make_record()
    service, invoice_repo, *_ = _make_service(record=record)

    response = service.get_invoice("tenant-abc", "inv-001")

    invoice_repo.get_by_id.assert_called_once_with("tenant-abc", "inv-001")
    assert response.invoice_id == "inv-001"
    assert response.vendor_name == "Acme Corp"
    assert response.total_amount == 1080.0


# ── Test 5: list_invoices returns InvoiceListResponse ────────────────────────

def test_list_invoices_returns_response():
    service, invoice_repo, *_ = _make_service()
    list_item = MagicMock(spec=InvoiceListItem)
    invoice_repo.list.return_value = ([list_item], None)

    result = service.list_invoices("tenant-abc", limit=10)

    invoice_repo.list.assert_called_once_with(
        tenant_id="tenant-abc", status=None, limit=10, cursor=None
    )
    assert result.count == 1
    assert result.next_cursor is None


# ── Test 6: delete_invoice soft-deletes PENDING_APPROVAL invoice ──────────────

def test_delete_invoice_calls_soft_delete():
    record = _make_record(status=InvoiceStatus.PENDING_APPROVAL)
    service, invoice_repo, *_ = _make_service(record=record)

    service.delete_invoice("tenant-abc", "inv-001")

    invoice_repo.soft_delete.assert_called_once_with("tenant-abc", "inv-001")


# ── Test 7: delete PROCESSED invoice raises ConflictError ────────────────────

def test_delete_processed_invoice_raises_conflict():
    record = _make_record(status=InvoiceStatus.PROCESSED)
    service, *_ = _make_service(record=record)

    with pytest.raises(ConflictError):
        service.delete_invoice("tenant-abc", "inv-001")


# ── Test 8: delete APPROVED invoice raises ConflictError ─────────────────────

def test_delete_approved_invoice_raises_conflict():
    record = _make_record(status=InvoiceStatus.APPROVED)
    service, *_ = _make_service(record=record)

    with pytest.raises(ConflictError):
        service.delete_invoice("tenant-abc", "inv-001")
