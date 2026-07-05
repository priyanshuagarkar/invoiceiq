"""
Unit tests for the OCR node.

Textract is mocked — no real AWS calls.
Tests cover: successful OCR, low confidence gate, Textract API error.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ai.nodes.ocr_node import ocr_node
from app.schemas.invoice import InvoiceStatus


# ── Fixtures ──────────────────────────────────────────────────────────────────


def _make_textract_response(confidence: float = 95.0) -> dict:
    """Minimal Textract AnalyzeExpense response for testing."""
    return {
        "ExpenseDocuments": [
            {
                "SummaryFields": [
                    {
                        "Type": {"Text": "VENDOR_NAME"},
                        "ValueDetection": {
                            "Text": "ACME Corp",
                            "Confidence": confidence,
                        },
                    },
                    {
                        "Type": {"Text": "TOTAL"},
                        "ValueDetection": {
                            "Text": "1500.00",
                            "Confidence": confidence,
                        },
                    },
                ],
                "LineItemGroups": [],
            }
        ]
    }


def _make_state(invoice_id: str = "inv-001", tenant_id: str = "tenant-abc") -> dict:
    return {
        "invoice_id": invoice_id,
        "tenant_id": tenant_id,
        "s3_raw_key": "invoices/tenant-abc/inv-001/invoice.pdf",
        "original_filename": "invoice.pdf",
        "content_type": "application/pdf",
        "current_node": "start",
        "error": None,
    }


def _make_mock_textract(response: dict):
    mock = MagicMock()
    mock.analyze_expense.return_value = response
    return mock


def _make_mock_repo():
    mock = MagicMock()
    mock.update_status.return_value = MagicMock()
    mock.get_by_id.return_value = MagicMock(status=InvoiceStatus.SUBMITTED)
    return mock


# ── Success case ──────────────────────────────────────────────────────────────


class TestOCRNodeSuccess:
    def test_returns_textract_response_in_state(self):
        textract = _make_mock_textract(_make_textract_response(confidence=90.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert result["textract_response"] is not None
        assert result["error"] is None

    def test_returns_flattened_fields(self):
        textract = _make_mock_textract(_make_textract_response(confidence=90.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert isinstance(result["textract_fields"], list)
        assert len(result["textract_fields"]) > 0
        assert result["textract_fields"][0]["label"] == "VENDOR_NAME"

    def test_confidence_score_computed(self):
        textract = _make_mock_textract(_make_textract_response(confidence=85.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert result["ocr_confidence"] == pytest.approx(0.85, abs=0.01)

    def test_status_advanced_to_extracting(self):
        textract = _make_mock_textract(_make_textract_response(confidence=90.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        # First call: OCR_IN_PROGRESS, second call: EXTRACTING
        calls = [c.kwargs.get("new_status") or c.args[2] for c in repo.update_status.call_args_list]
        assert InvoiceStatus.OCR_IN_PROGRESS in calls
        assert InvoiceStatus.EXTRACTING in calls


# ── Low confidence ────────────────────────────────────────────────────────────


class TestOCRNodeLowConfidence:
    def test_error_set_in_state(self):
        # 40% confidence < 60% threshold
        textract = _make_mock_textract(_make_textract_response(confidence=40.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert result["error"] is not None
        assert "confidence" in result["error"].lower()

    def test_status_set_to_ocr_failed(self):
        textract = _make_mock_textract(_make_textract_response(confidence=40.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        calls = [c.kwargs.get("new_status") or c.args[2] for c in repo.update_status.call_args_list]
        assert InvoiceStatus.OCR_FAILED in calls

    def test_textract_fields_still_returned(self):
        """Even on low confidence, return the fields so they can be inspected."""
        textract = _make_mock_textract(_make_textract_response(confidence=30.0))
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert result["textract_fields"] is not None


# ── Textract API error ────────────────────────────────────────────────────────


class TestOCRNodeTextractError:
    def test_error_state_returned_on_api_failure(self):
        textract = MagicMock()
        textract.analyze_expense.side_effect = Exception("Textract quota exceeded")
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            result = ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        assert result["error"] is not None
        assert result["textract_response"] is None

    def test_ocr_failed_status_on_api_error(self):
        textract = MagicMock()
        textract.analyze_expense.side_effect = Exception("timeout")
        repo = _make_mock_repo()

        with patch("ai.nodes.ocr_node.settings") as mock_settings:
            mock_settings.s3_invoices_raw_bucket = "raw-bucket"
            mock_settings.ocr_confidence_minimum = 0.60

            ocr_node(_make_state(), textract_client=textract, invoice_repo=repo)

        calls = [c.kwargs.get("new_status") or c.args[2] for c in repo.update_status.call_args_list]
        assert InvoiceStatus.OCR_FAILED in calls
