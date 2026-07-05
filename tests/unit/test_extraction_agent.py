"""
Unit tests for ai/nodes/extraction_agent.py.

All external dependencies are mocked:
  - BedrockClient.invoke_with_tool  — mocked to return controlled tool_use responses
  - load_prompt                     — mocked to avoid disk reads in fast unit tests
  - InvoiceRepository               — mocked to verify DynamoDB status updates

Test matrix:
  1. Successful extraction on first attempt
  2. Returns None fields for missing data (not fabricated)
  3. JSON/Pydantic failure on attempt 1 → succeeds on retry (attempt 2)
  4. Fails on all 3 attempts → error set in state
  5. Low-field invoice extracts what is available
  6. Empty textract fields → state error set correctly
  7. Bedrock client not injected → uses get_bedrock_client() (monkeypatched)
  8. DynamoDB repo update_status called on success with VALIDATING
"""

from __future__ import annotations

from functools import partial
from unittest.mock import MagicMock, patch

import pytest

from ai.nodes.extraction_agent import (
    _compress_textract_fields,
    extraction_agent,
)
from app.schemas.invoice import InvoiceStatus


# ── Helpers ───────────────────────────────────────────────────────────────────

GOOD_EXTRACTION = {
    "vendor_name": "Acme Supplies Ltd",
    "vendor_address": "123 Main St",
    "vendor_tax_id": None,
    "invoice_number": "INV-001",
    "invoice_date": "2024-01-15",
    "due_date": "2024-02-15",
    "po_number": "PO-100",
    "currency": "USD",
    "subtotal": 1000.0,
    "tax_amount": 80.0,
    "total_amount": 1080.0,
    "line_items": [{"description": "Consulting", "quantity": 1, "unit_price": 1000.0, "amount": 1000.0}],
    "notes": None,
    "extraction_confidence": 0.95,
}

MINIMAL_EXTRACTION = {
    "vendor_name": "TechCo GmbH",
    "vendor_address": None,
    "vendor_tax_id": None,
    "invoice_number": "2024/001",
    "invoice_date": None,
    "due_date": None,
    "po_number": None,
    "currency": "EUR",
    "subtotal": None,
    "tax_amount": None,
    "total_amount": 5000.0,
    "line_items": [],
    "notes": None,
    "extraction_confidence": 0.72,
}

BASE_STATE = {
    "invoice_id": "inv-test-001",
    "tenant_id": "tenant-abc",
    "correlation_id": "corr-xyz",
    "textract_fields": [
        {"label": "VENDOR_NAME", "value": "Acme Supplies Ltd", "confidence": 0.99},
        {"label": "TOTAL", "value": "$1,080.00", "confidence": 0.98},
    ],
}


def _make_bedrock(tool_result: dict):
    """Build a MagicMock BedrockClient that returns tool_result."""
    client = MagicMock()
    client.invoke_with_tool.return_value = tool_result
    return client


# ── Test 1: Successful extraction on first attempt ─────────────────────────────


def test_extraction_success_first_attempt():
    bedrock = _make_bedrock(GOOD_EXTRACTION)
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    assert result["error"] is None
    assert result["extraction_retry_count"] == 0
    assert result["extraction_confidence"] == 0.95
    assert result["extracted_invoice"]["vendor_name"] == "Acme Supplies Ltd"
    assert result["extracted_invoice"]["total_amount"] == 1080.0
    assert result["current_node"] == "extraction_agent"


# ── Test 2: Null fields for missing data — not fabricated ──────────────────────


def test_extraction_null_fields_for_missing_data():
    bedrock = _make_bedrock(MINIMAL_EXTRACTION)
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    inv = result["extracted_invoice"]
    assert inv["vendor_name"] == "TechCo GmbH"
    assert inv["invoice_date"] is None
    assert inv["subtotal"] is None
    assert inv["po_number"] is None
    assert inv["line_items"] == []
    assert result["error"] is None


# ── Test 3: Parse failure on attempt 1, success on attempt 2 (correction retry) ─


def test_extraction_correction_prompt_retry_success():
    bedrock = MagicMock()
    # First call raises a validation error (bad key); second call succeeds
    bedrock.invoke_with_tool.side_effect = [
        KeyError("total_amount"),    # attempt 1 fails
        GOOD_EXTRACTION,             # attempt 2 succeeds
    ]
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    assert result["error"] is None
    assert result["extraction_retry_count"] == 1
    assert bedrock.invoke_with_tool.call_count == 2
    assert result["extracted_invoice"]["invoice_number"] == "INV-001"


# ── Test 4: All retries exhausted → error in state ────────────────────────────


def test_extraction_all_retries_exhausted():
    bedrock = MagicMock()
    bedrock.invoke_with_tool.side_effect = KeyError("missing_field")
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    assert result["error"] is not None
    assert "extraction failed" in result["error"].lower()
    assert result["extracted_invoice"] is None
    assert result["extraction_confidence"] == 0.0
    assert result["extraction_retry_count"] == 3
    assert result["error_node"] == "extraction_agent"


# ── Test 5: Empty textract fields — invokes model but with empty context ───────


def test_extraction_with_empty_textract_fields():
    state = {**BASE_STATE, "textract_fields": []}
    bedrock = _make_bedrock(GOOD_EXTRACTION)
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(state, bedrock_client=bedrock, invoice_repo=repo)

    # Model is still called; state should contain extraction result
    assert bedrock.invoke_with_tool.called
    assert result["extracted_invoice"] is not None


# ── Test 6: No textract_fields key in state ───────────────────────────────────


def test_extraction_no_textract_fields_key():
    state = {
        "invoice_id": "inv-002",
        "tenant_id": "tenant-abc",
        "correlation_id": "corr-001",
        # textract_fields intentionally absent
    }
    bedrock = _make_bedrock(GOOD_EXTRACTION)
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(state, bedrock_client=bedrock, invoice_repo=repo)

    # Should still attempt extraction (model gets "(no fields detected)" text)
    assert bedrock.invoke_with_tool.called


# ── Test 7: DynamoDB repo update_status called with VALIDATING on success ──────


def test_extraction_calls_repo_update_status_on_success():
    bedrock = _make_bedrock(GOOD_EXTRACTION)
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    repo.update_status.assert_called_once()
    call_kwargs = repo.update_status.call_args
    assert call_kwargs.kwargs["new_status"] == InvoiceStatus.VALIDATING
    assert call_kwargs.kwargs["tenant_id"] == "tenant-abc"
    assert call_kwargs.kwargs["invoice_id"] == "inv-test-001"


# ── Test 8: DynamoDB repo update_status called with FAILED on all retries exhausted ─


def test_extraction_calls_repo_update_status_failed_on_exhaustion():
    bedrock = MagicMock()
    bedrock.invoke_with_tool.side_effect = TypeError("unexpected None")
    repo = MagicMock()

    with patch("ai.nodes.extraction_agent.load_prompt", return_value="Extract: {textract_fields}"):
        result = extraction_agent(BASE_STATE, bedrock_client=bedrock, invoice_repo=repo)

    repo.update_status.assert_called_once()
    call_kwargs = repo.update_status.call_args
    assert call_kwargs.kwargs["new_status"] == InvoiceStatus.FAILED
    assert result["error"] is not None


# ── Helper function tests ──────────────────────────────────────────────────────


def test_compress_textract_fields_empty():
    result = _compress_textract_fields(None)
    assert result == "(no fields detected)"


def test_compress_textract_fields_filters_empty_values():
    fields = [
        {"label": "VENDOR", "value": "Acme", "confidence": 0.99},
        {"label": "BLANK", "value": "", "confidence": 0.5},
        {"label": "TOTAL", "value": "100.00", "confidence": 0.95},
    ]
    result = _compress_textract_fields(fields)
    assert "VENDOR: Acme" in result
    assert "BLANK" not in result
    assert "TOTAL: 100.00" in result


def test_compress_textract_fields_truncates_large_input():
    # Generate more fields than the token budget can hold
    fields = [
        {"label": f"FIELD_{i}", "value": "x" * 100, "confidence": 0.9}
        for i in range(200)
    ]
    result = _compress_textract_fields(fields)
    assert "... (truncated)" in result
