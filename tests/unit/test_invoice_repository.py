"""
Unit tests for InvoiceRepository.

DynamoDB is mocked with unittest.mock — no real AWS or LocalStack required.
Each test exercises one behaviour: create, get_by_id, update_status, list.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.core.exceptions import (
    ConflictError,
    InvoiceNotFoundError,
    InvalidStateTransitionError,
)
from app.repositories.invoice_repository import InvoiceRepository, _item_to_record, _pk
from app.schemas.invoice import InvoiceRecord, InvoiceStatus


def _make_record(**kwargs) -> InvoiceRecord:
    defaults = {
        "invoice_id": "inv-001",
        "tenant_id": "tenant-abc",
        "status": InvoiceStatus.SUBMITTED,
        "submitted_by": "user-1",
        "submitted_at": "2024-01-15T10:00:00+00:00",
        "updated_at": "2024-01-15T10:00:00+00:00",
        "original_filename": "invoice.pdf",
        "s3_raw_key": "invoices/tenant-abc/inv-001/invoice.pdf",
        "file_size_bytes": 102400,
        "content_type": "application/pdf",
    }
    defaults.update(kwargs)
    return InvoiceRecord(**defaults)


def _make_repo() -> tuple[InvoiceRepository, MagicMock]:
    """Return (repo, mock_table) for a repository under test."""
    mock_resource = MagicMock()
    mock_table = MagicMock()
    mock_resource.Table.return_value = mock_table
    repo = InvoiceRepository(mock_resource, "invoiceiq-invoices-test")
    return repo, mock_table


# ── create ────────────────────────────────────────────────────────────────────


class TestCreate:
    def test_puts_item_to_dynamodb(self):
        repo, table = _make_repo()
        record = _make_record()
        table.put_item.return_value = {}

        result = repo.create(record)

        table.put_item.assert_called_once()
        call_kwargs = table.put_item.call_args.kwargs
        assert call_kwargs["Item"]["invoice_id"] == "inv-001"
        assert call_kwargs["Item"]["tenant_id"] == "tenant-abc"
        assert call_kwargs["Item"]["PK"] == "tenant-abc#inv-001"
        assert call_kwargs["Item"]["SK"] == "INVOICE"
        assert result.invoice_id == "inv-001"

    def test_raises_conflict_on_duplicate_invoice(self):
        repo, table = _make_repo()
        record = _make_record()

        # Simulate DynamoDB ConditionalCheckFailedException
        exc_class = type(
            "ConditionalCheckFailedException",
            (Exception,),
            {},
        )
        table.meta.client.exceptions.ConditionalCheckFailedException = exc_class
        table.put_item.side_effect = exc_class("condition failed")

        with pytest.raises(ConflictError):
            repo.create(record)

    def test_gsi1pk_contains_status(self):
        repo, table = _make_repo()
        record = _make_record(status=InvoiceStatus.SUBMITTED)
        table.put_item.return_value = {}

        repo.create(record)

        item = table.put_item.call_args.kwargs["Item"]
        assert item["GSI1PK"] == "tenant-abc#SUBMITTED"


# ── get_by_id ─────────────────────────────────────────────────────────────────


class TestGetById:
    def _make_dynamo_item(self) -> dict:
        return {
            "PK": "tenant-abc#inv-001",
            "SK": "INVOICE",
            "invoice_id": "inv-001",
            "tenant_id": "tenant-abc",
            "status": "SUBMITTED",
            "submitted_by": "user-1",
            "submitted_at": "2024-01-15T10:00:00+00:00",
            "updated_at": "2024-01-15T10:00:00+00:00",
            "original_filename": "invoice.pdf",
            "s3_raw_key": "invoices/tenant-abc/inv-001/invoice.pdf",
            "file_size_bytes": 102400,
            "content_type": "application/pdf",
            "GSI1PK": "tenant-abc#SUBMITTED",
            "GSI1SK": "2024-01-15T10:00:00+00:00",
        }

    def test_returns_invoice_record(self):
        repo, table = _make_repo()
        table.get_item.return_value = {"Item": self._make_dynamo_item()}

        result = repo.get_by_id("tenant-abc", "inv-001")

        assert result.invoice_id == "inv-001"
        assert result.tenant_id == "tenant-abc"
        assert result.status == InvoiceStatus.SUBMITTED

    def test_queries_with_correct_key(self):
        repo, table = _make_repo()
        table.get_item.return_value = {"Item": self._make_dynamo_item()}

        repo.get_by_id("tenant-abc", "inv-001")

        table.get_item.assert_called_once_with(
            Key={"PK": "tenant-abc#inv-001", "SK": "INVOICE"}
        )

    def test_raises_not_found_when_item_missing(self):
        repo, table = _make_repo()
        table.get_item.return_value = {}  # no "Item" key

        with pytest.raises(InvoiceNotFoundError):
            repo.get_by_id("tenant-abc", "inv-999")

    def test_tenant_isolation_pk_includes_tenant_id(self):
        repo, table = _make_repo()
        table.get_item.return_value = {}

        try:
            repo.get_by_id("tenant-xyz", "inv-001")
        except InvoiceNotFoundError:
            pass

        key_used = table.get_item.call_args.kwargs["Key"]["PK"]
        assert key_used.startswith("tenant-xyz#")
        assert "inv-001" in key_used


# ── update_status ──────────────────────────────────────────────────────────────


class TestUpdateStatus:
    def _stub_get(self, table: MagicMock, status: InvoiceStatus = InvoiceStatus.SUBMITTED):
        item = {
            "PK": "tenant-abc#inv-001",
            "SK": "INVOICE",
            "invoice_id": "inv-001",
            "tenant_id": "tenant-abc",
            "status": status.value,
            "submitted_by": "user-1",
            "submitted_at": "2024-01-15T10:00:00+00:00",
            "updated_at": "2024-01-15T10:00:00+00:00",
            "original_filename": "invoice.pdf",
            "s3_raw_key": "invoices/tenant-abc/inv-001/invoice.pdf",
            "file_size_bytes": 102400,
            "content_type": "application/pdf",
            "GSI1PK": f"tenant-abc#{status.value}",
            "GSI1SK": "2024-01-15T10:00:00+00:00",
        }
        table.get_item.return_value = {"Item": item}
        return item

    def test_valid_transition_calls_update_item(self):
        repo, table = _make_repo()
        self._stub_get(table, InvoiceStatus.SUBMITTED)
        table.update_item.return_value = {}

        repo.update_status("tenant-abc", "inv-001", InvoiceStatus.OCR_IN_PROGRESS)

        table.update_item.assert_called_once()

    def test_invalid_transition_raises_conflict(self):
        repo, table = _make_repo()
        # PROCESSED is terminal — cannot transition to anything
        self._stub_get(table, InvoiceStatus.PROCESSED)

        with pytest.raises(InvalidStateTransitionError):
            repo.update_status("tenant-abc", "inv-001", InvoiceStatus.SUBMITTED)

    def test_extra_attrs_included_in_update(self):
        repo, table = _make_repo()
        self._stub_get(table, InvoiceStatus.OCR_IN_PROGRESS)
        table.update_item.return_value = {}

        repo.update_status(
            "tenant-abc",
            "inv-001",
            InvoiceStatus.EXTRACTING,
            extra_attrs={"ocr_confidence": 0.95},
        )

        call_kwargs = table.update_item.call_args.kwargs
        assert ":ocr_confidence" in call_kwargs["ExpressionAttributeValues"]
        assert call_kwargs["ExpressionAttributeValues"][":ocr_confidence"] == 0.95


# ── list ──────────────────────────────────────────────────────────────────────


class TestList:
    def test_queries_status_index_when_status_provided(self):
        repo, table = _make_repo()
        table.query.return_value = {"Items": [], "Count": 0}

        items, cursor = repo.list("tenant-abc", status=InvoiceStatus.SUBMITTED)

        call_kwargs = table.query.call_args.kwargs
        assert call_kwargs.get("IndexName") == "StatusIndex"
        assert items == []
        assert cursor is None

    def test_returns_list_items(self):
        repo, table = _make_repo()
        dynamo_item = {
            "PK": "tenant-abc#inv-001",
            "SK": "INVOICE",
            "invoice_id": "inv-001",
            "tenant_id": "tenant-abc",
            "status": "SUBMITTED",
            "submitted_by": "user-1",
            "submitted_at": "2024-01-15T10:00:00+00:00",
            "updated_at": "2024-01-15T10:00:00+00:00",
            "original_filename": "invoice.pdf",
            "s3_raw_key": "invoices/tenant-abc/inv-001/invoice.pdf",
            "file_size_bytes": 102400,
            "content_type": "application/pdf",
            "GSI1PK": "tenant-abc#SUBMITTED",
            "GSI1SK": "2024-01-15T10:00:00+00:00",
        }
        table.query.return_value = {"Items": [dynamo_item]}

        items, _ = repo.list("tenant-abc", status=InvoiceStatus.SUBMITTED)

        assert len(items) == 1
        assert items[0].invoice_id == "inv-001"

    def test_returns_cursor_when_more_pages(self):
        repo, table = _make_repo()
        last_key = {"PK": "tenant-abc#inv-001", "SK": "INVOICE"}
        table.query.return_value = {
            "Items": [],
            "LastEvaluatedKey": last_key,
        }

        _, cursor = repo.list("tenant-abc", status=InvoiceStatus.SUBMITTED)

        assert cursor is not None
        assert isinstance(cursor, str)
