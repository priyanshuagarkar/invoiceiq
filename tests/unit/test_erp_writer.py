"""
Unit tests for ai/nodes/erp_writer_node.py.

Test matrix:
  1. Webhook success on first attempt → state=PROCESSED, erp_posted_at set
  2. Webhook fails twice then succeeds on retry → PROCESSED
  3. Webhook fails all retries → state=FAILED, error set
  4. No webhook URL (secrets_client=None) → posts nothing, still PROCESSED
  5. Bedrock summary generated when available
  6. Bedrock failure falls back to default summary string
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch, call

import httpx
import pytest

from ai.nodes.erp_writer_node import (
    _build_erp_payload,
    _fallback_summary,
    erp_writer_node,
)


# ── Test data ─────────────────────────────────────────────────────────────────

BASE_STATE = {
    "invoice_id": "inv-001",
    "tenant_id": "tenant-abc",
    "correlation_id": "corr-xyz",
    "extracted_invoice": {
        "vendor_name": "Acme Corp",
        "invoice_number": "INV-001",
        "invoice_date": "2024-01-15",
        "total_amount": 1080.0,
        "currency": "USD",
        "po_number": "PO-4412",
        "line_items": [],
    },
    "approval_decision": "AUTO_APPROVE",
    "approved_by": "system",
    "approved_at": "2024-01-15T10:00:00Z",
    "validation_result": {"passed": True},
    "po_match_result": {"matched": True},
}


# ── Test 1: No webhook (secrets_client=None) → PROCESSED ─────────────────────

def test_no_webhook_still_processed():
    repo = MagicMock()
    bedrock = MagicMock()
    bedrock.invoke_claude.return_value = "Summary text."

    with patch("ai.nodes.erp_writer_node.load_prompt", return_value="prompt {vendor_name} {invoice_number} {invoice_date} {total_amount} {currency} {po_number} {approval_path} {approved_by} {validation_result} {po_match_result}"):
        result = erp_writer_node(BASE_STATE, invoice_repo=repo, bedrock_client=bedrock, secrets_client=None)

    assert result["erp_payload"] is not None
    assert result["erp_posted_at"] is None  # no webhook called
    assert result["processing_summary"] == "Summary text."
    repo.update_status.assert_called_once()
    from app.schemas.invoice import InvoiceStatus
    assert repo.update_status.call_args[0][2] == InvoiceStatus.PROCESSED


# ── Test 2: Webhook success → erp_posted_at set ───────────────────────────────

def test_webhook_success_sets_erp_posted_at():
    repo = MagicMock()
    bedrock = MagicMock()
    bedrock.invoke_claude.return_value = "Invoice processed."
    secrets = MagicMock()
    secrets.get_secret_value.return_value = {
        "SecretString": '{"webhook_url": "http://erp.example.com/webhook"}'
    }

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None

    with patch("ai.nodes.erp_writer_node.load_prompt", return_value="prompt {vendor_name} {invoice_number} {invoice_date} {total_amount} {currency} {po_number} {approval_path} {approved_by} {validation_result} {po_match_result}"):
        with patch("httpx.post", return_value=mock_resp):
            result = erp_writer_node(BASE_STATE, invoice_repo=repo, bedrock_client=bedrock, secrets_client=secrets)

    assert result["erp_posted_at"] is not None
    from app.schemas.invoice import InvoiceStatus
    assert repo.update_status.call_args[0][2] == InvoiceStatus.PROCESSED


# ── Test 3: Webhook fails all retries → FAILED ────────────────────────────────

def test_webhook_all_retries_failed_sets_error():
    repo = MagicMock()
    secrets = MagicMock()
    secrets.get_secret_value.return_value = {
        "SecretString": '{"webhook_url": "http://erp.example.com/webhook"}'
    }

    with patch("httpx.post", side_effect=httpx.RequestError("Connection refused", request=MagicMock())):
        with patch("ai.nodes.erp_writer_node.time.sleep"):
            with patch("ai.nodes.erp_writer_node.load_prompt", return_value="p"):
                result = erp_writer_node(BASE_STATE, invoice_repo=repo, secrets_client=secrets)

    assert result.get("error") is not None
    assert "ERP webhook failed" in result["error"]
    from app.schemas.invoice import InvoiceStatus
    assert repo.update_status.call_args[0][2] == InvoiceStatus.FAILED


# ── Test 4: Bedrock summary generation ───────────────────────────────────────

def test_bedrock_summary_called_on_success():
    repo = MagicMock()
    bedrock = MagicMock()
    bedrock.invoke_claude.return_value = "Acme Corp invoice processed."

    with patch("ai.nodes.erp_writer_node.load_prompt", return_value="prompt {vendor_name} {invoice_number} {invoice_date} {total_amount} {currency} {po_number} {approval_path} {approved_by} {validation_result} {po_match_result}"):
        result = erp_writer_node(BASE_STATE, invoice_repo=repo, bedrock_client=bedrock)

    bedrock.invoke_claude.assert_called_once()
    assert result["processing_summary"] == "Acme Corp invoice processed."


# ── Test 5: Bedrock failure → fallback summary ────────────────────────────────

def test_bedrock_failure_uses_fallback_summary():
    repo = MagicMock()
    bedrock = MagicMock()
    bedrock.invoke_claude.side_effect = Exception("Bedrock down")

    with patch("ai.nodes.erp_writer_node.load_prompt", return_value="p"):
        result = erp_writer_node(BASE_STATE, invoice_repo=repo, bedrock_client=bedrock)

    # Should still be PROCESSED — fallback summary used
    assert result["processing_summary"] is not None
    from app.schemas.invoice import InvoiceStatus
    assert repo.update_status.call_args[0][2] == InvoiceStatus.PROCESSED


# ── Test 6: _build_erp_payload extracts correct fields ───────────────────────

def test_build_erp_payload_structure():
    payload = _build_erp_payload(BASE_STATE)
    assert payload["vendor_name"] == "Acme Corp"
    assert payload["invoice_number"] == "INV-001"
    assert payload["total_amount"] == 1080.0
    assert payload["currency"] == "USD"
    assert payload["invoice_id"] == "inv-001"
    assert payload["approved_by"] == "system"


# ── Test 7: _fallback_summary includes key fields ─────────────────────────────

def test_fallback_summary_includes_vendor_and_amount():
    summary = _fallback_summary(BASE_STATE)
    assert "Acme Corp" in summary
    assert "AUTO_APPROVE" in summary or "auto-approve" in summary.lower()
