"""
Unit tests for DocumentRepository.

S3 is mocked at the boto3 level — no real AWS or LocalStack required.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ExternalServiceError, FileTooLargeError, UnsupportedFileTypeError
from app.repositories.document_repository import DocumentRepository


def _make_repo() -> tuple[DocumentRepository, MagicMock]:
    mock_s3 = MagicMock()
    repo = DocumentRepository(
        s3_client=mock_s3,
        raw_bucket="invoiceiq-raw-test",
        processed_bucket="invoiceiq-processed-test",
    )
    return repo, mock_s3


# ── upload_raw ────────────────────────────────────────────────────────────────


class TestUploadRaw:
    def test_puts_object_to_correct_bucket(self):
        repo, s3 = _make_repo()
        s3.put_object.return_value = {}

        key = repo.upload_raw(
            tenant_id="tenant-abc",
            invoice_id="inv-001",
            filename="invoice.pdf",
            content=b"PDF content",
            content_type="application/pdf",
        )

        s3.put_object.assert_called_once()
        call_kwargs = s3.put_object.call_args.kwargs
        assert call_kwargs["Bucket"] == "invoiceiq-raw-test"

    def test_returns_s3_key_with_correct_structure(self):
        repo, s3 = _make_repo()
        s3.put_object.return_value = {}

        key = repo.upload_raw(
            tenant_id="tenant-abc",
            invoice_id="inv-001",
            filename="invoice.pdf",
            content=b"data",
            content_type="application/pdf",
        )

        assert key == "invoices/tenant-abc/inv-001/invoice.pdf"

    def test_raises_external_service_error_on_s3_failure(self):
        repo, s3 = _make_repo()
        s3.put_object.side_effect = Exception("S3 connection failed")

        with pytest.raises(ExternalServiceError):
            repo.upload_raw(
                tenant_id="t",
                invoice_id="i",
                filename="f.pdf",
                content=b"data",
                content_type="application/pdf",
            )

    def test_includes_tenant_metadata(self):
        repo, s3 = _make_repo()
        s3.put_object.return_value = {}

        repo.upload_raw(
            tenant_id="tenant-abc",
            invoice_id="inv-001",
            filename="invoice.pdf",
            content=b"data",
            content_type="application/pdf",
        )

        metadata = s3.put_object.call_args.kwargs["Metadata"]
        assert metadata["tenant-id"] == "tenant-abc"
        assert metadata["invoice-id"] == "inv-001"


# ── get_raw ───────────────────────────────────────────────────────────────────


class TestGetRaw:
    def test_returns_file_bytes(self):
        repo, s3 = _make_repo()
        mock_body = MagicMock()
        mock_body.read.return_value = b"PDF bytes"
        s3.get_object.return_value = {"Body": mock_body}

        result = repo.get_raw("invoices/tenant-abc/inv-001/invoice.pdf")

        assert result == b"PDF bytes"
        s3.get_object.assert_called_once_with(
            Bucket="invoiceiq-raw-test",
            Key="invoices/tenant-abc/inv-001/invoice.pdf",
        )

    def test_raises_on_s3_failure(self):
        repo, s3 = _make_repo()
        s3.get_object.side_effect = Exception("not found")

        with pytest.raises(ExternalServiceError):
            repo.get_raw("invoices/tenant-abc/inv-001/missing.pdf")


# ── put_processed ─────────────────────────────────────────────────────────────


class TestPutProcessed:
    def test_writes_to_processed_bucket(self):
        repo, s3 = _make_repo()
        s3.put_object.return_value = {}

        key = repo.put_processed(
            tenant_id="tenant-abc",
            invoice_id="inv-001",
            data={"vendor_name": "ACME"},
        )

        call_kwargs = s3.put_object.call_args.kwargs
        assert call_kwargs["Bucket"] == "invoiceiq-processed-test"
        assert key == "invoices/tenant-abc/inv-001/result.json"
        assert call_kwargs["ContentType"] == "application/json"


# ── validate_file_type ────────────────────────────────────────────────────────


class TestValidateFileType:
    @pytest.mark.parametrize("ct", [
        "application/pdf",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/tiff",
    ])
    def test_allowed_types_pass(self, ct: str):
        DocumentRepository.validate_file_type(ct)  # no exception

    @pytest.mark.parametrize("ct", [
        "text/plain",
        "application/msword",
        "application/zip",
        "image/gif",
        "application/octet-stream",
    ])
    def test_disallowed_types_raise(self, ct: str):
        with pytest.raises(UnsupportedFileTypeError):
            DocumentRepository.validate_file_type(ct)


# ── validate_file_size ────────────────────────────────────────────────────────


class TestValidateFileSize:
    def test_accepts_file_under_limit(self):
        DocumentRepository.validate_file_size(1024)  # 1 KB — no exception

    def test_accepts_exactly_10mb(self):
        DocumentRepository.validate_file_size(10 * 1024 * 1024)  # no exception

    def test_rejects_file_over_limit(self):
        with pytest.raises(FileTooLargeError):
            DocumentRepository.validate_file_size(10 * 1024 * 1024 + 1)
