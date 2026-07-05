"""
Unit tests for ai/nodes/po_matcher_agent.py.

Test matrix:
  1. No PO number → matched=False, no error
  2. PO not found in repo → exception in result with UNKNOWN_PO
  3. PO found from state (po_record already set) — exact match → matched=True
  4. PO found from repo (po_record not in state) — exact match → matched=True
  5. Line item variance within tolerance → matched=True, no exceptions
  6. Line item variance exceeds tolerance → matched=False, tolerance_exceptions populated
  7. Invoice has more lines than PO → extra lines flagged as 100% variance
  8. LLM explanation called when exceptions exist
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ai.nodes.po_matcher_agent import (
    _compute_line_variance,
    _match_line_items,
    po_matcher_agent,
)


# ── Test data ─────────────────────────────────────────────────────────────────

PO_LINE_ITEMS = [
    {"po_line_number": "1", "description": "Consulting", "amount": 1000.0},
    {"po_line_number": "2", "description": "Expenses", "amount": 100.0},
]

INVOICE_LINE_ITEMS = [
    {"description": "Consulting Services", "amount": 1000.0},
    {"description": "Travel Expenses", "amount": 100.0},
]

PO_RECORD_DICT = {
    "po_id": "po-001",
    "tenant_id": "tenant-abc",
    "po_number": "PO-4412",
    "vendor_id": None,
    "vendor_name": "Acme Corp",
    "issue_date": "2024-01-01",
    "expiry_date": None,
    "total_amount": 1100.0,
    "remaining_amount": 1100.0,
    "currency": "USD",
    "status": "OPEN",
    "line_items": PO_LINE_ITEMS,
    "created_at": "2024-01-01T00:00:00Z",
    "updated_at": "2024-01-01T00:00:00Z",
}

BASE_STATE = {
    "invoice_id": "inv-001",
    "tenant_id": "tenant-abc",
    "correlation_id": "corr-xyz",
    "extracted_invoice": {
        "vendor_name": "Acme Corp",
        "invoice_number": "INV-001",
        "po_number": "PO-4412",
        "total_amount": 1100.0,
        "line_items": INVOICE_LINE_ITEMS,
    },
    "po_record": PO_RECORD_DICT,
}


def _make_bedrock(explanation: str = "Mismatch explanation."):
    client = MagicMock()
    client.invoke_claude.return_value = explanation
    return client


# ── Test 1: No PO number → matched=False, explanation set ─────────────────────

def test_no_po_number_returns_no_match():
    state = {**BASE_STATE, "extracted_invoice": {"vendor_name": "Acme", "total_amount": 100.0}}
    with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt"):
        result = po_matcher_agent(state)

    assert result["po_match_result"]["matched"] is False
    assert result["po_match_result"]["po_number"] is None
    assert "No PO number" in (result["po_match_result"]["explanation"] or "")


# ── Test 2: PO not found in repo, not in state ────────────────────────────────

def test_po_not_found_sets_exception():
    state = {**BASE_STATE, "po_record": None}
    po_repo = MagicMock()
    po_repo.get_by_po_number.return_value = None

    with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt"):
        result = po_matcher_agent(state, po_repo=po_repo)

    assert result["po_match_result"]["matched"] is False
    assert result["po_match_result"]["po_number"] == "PO-4412"
    exceptions = result["po_match_result"]["tolerance_exceptions"]
    assert any(e.get("rule") == "UNKNOWN_PO" for e in exceptions)


# ── Test 3: PO from state, exact match ────────────────────────────────────────

def test_exact_match_from_state_po_record():
    bedrock = _make_bedrock()
    with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt"):
        result = po_matcher_agent(BASE_STATE, bedrock_client=bedrock)

    assert result["po_match_result"]["matched"] is True
    assert result["po_match_result"]["tolerance_exceptions"] == []
    assert result["po_match_result"]["po_number"] == "PO-4412"
    bedrock.invoke_claude.assert_not_called()  # no exceptions → no LLM call


# ── Test 4: PO from repo (po_record not in state) ─────────────────────────────

def test_exact_match_from_repo():
    from app.schemas.po import PORecord, POLineItem
    po = PORecord(
        po_id="po-001",
        tenant_id="tenant-abc",
        po_number="PO-4412",
        total_amount=1100.0,
        remaining_amount=1100.0,
        currency="USD",
        issue_date="2024-01-01",
        status="OPEN",
        line_items=[
            POLineItem(po_line_number="1", description="Consulting", amount=1000.0),
            POLineItem(po_line_number="2", description="Expenses", amount=100.0),
        ],
        created_at="2024-01-01T00:00:00Z",
        updated_at="2024-01-01T00:00:00Z",
    )
    po_repo = MagicMock()
    po_repo.get_by_po_number.return_value = po
    state = {**BASE_STATE, "po_record": None}

    with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt"):
        result = po_matcher_agent(state, po_repo=po_repo, bedrock_client=_make_bedrock())

    assert result["po_match_result"]["matched"] is True
    assert result["po_match_result"]["tolerance_exceptions"] == []


# ── Test 5: Line variance within tolerance ────────────────────────────────────

def test_within_tolerance_no_exceptions():
    # Invoice line amounts slightly different but within 2%
    state = {
        **BASE_STATE,
        "extracted_invoice": {
            **BASE_STATE["extracted_invoice"],
            "line_items": [
                {"description": "Consulting", "amount": 1005.0},  # 0.5% variance
                {"description": "Expenses", "amount": 101.0},      # 1.0% variance
            ],
        },
    }
    with patch("ai.nodes.po_matcher_agent.settings") as mock_settings:
        mock_settings.po_tolerance_pct = 2.0
        with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt"):
            result = po_matcher_agent(state, bedrock_client=_make_bedrock())

    assert result["po_match_result"]["matched"] is True
    assert result["po_match_result"]["tolerance_exceptions"] == []


# ── Test 6: Line variance exceeds tolerance ───────────────────────────────────

def test_exceeds_tolerance_flags_exception():
    state = {
        **BASE_STATE,
        "extracted_invoice": {
            **BASE_STATE["extracted_invoice"],
            "line_items": [
                {"description": "Consulting", "amount": 1200.0},  # 20% over PO
                {"description": "Expenses", "amount": 100.0},
            ],
        },
    }
    bedrock = _make_bedrock("Line 1 is 20% over PO amount.")
    with patch("ai.nodes.po_matcher_agent.settings") as mock_settings:
        mock_settings.po_tolerance_pct = 2.0
        with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt {invoice_line_items} {po_line_items} {tolerance_exceptions} {total_variance_pct}"):
            result = po_matcher_agent(state, bedrock_client=bedrock)

    assert result["po_match_result"]["matched"] is False
    assert len(result["po_match_result"]["tolerance_exceptions"]) >= 1
    exc = result["po_match_result"]["tolerance_exceptions"][0]
    assert exc["variance_pct"] > 2.0
    bedrock.invoke_claude.assert_called_once()  # LLM called for explanation


# ── Test 7: Invoice has more lines than PO ────────────────────────────────────

def test_extra_invoice_lines_flagged():
    state = {
        **BASE_STATE,
        "extracted_invoice": {
            **BASE_STATE["extracted_invoice"],
            "line_items": [
                {"description": "Consulting", "amount": 1000.0},
                {"description": "Expenses", "amount": 100.0},
                {"description": "Extra Line", "amount": 500.0},  # no PO line
            ],
        },
    }
    bedrock = _make_bedrock("Extra line not on PO.")
    with patch("ai.nodes.po_matcher_agent.settings") as mock_settings:
        mock_settings.po_tolerance_pct = 2.0
        with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt {invoice_line_items} {po_line_items} {tolerance_exceptions} {total_variance_pct}"):
            result = po_matcher_agent(state, bedrock_client=bedrock)

    assert result["po_match_result"]["matched"] is False
    # The extra line should be in exceptions
    exception_indices = [e["line_index"] for e in result["po_match_result"]["tolerance_exceptions"]]
    assert 2 in exception_indices


# ── Test 8: LLM explanation failure handled gracefully ───────────────────────

def test_llm_explanation_failure_handled_gracefully():
    bedrock = MagicMock()
    bedrock.invoke_claude.side_effect = Exception("Bedrock down")
    state = {
        **BASE_STATE,
        "extracted_invoice": {
            **BASE_STATE["extracted_invoice"],
            "line_items": [{"description": "Big Item", "amount": 5000.0}],  # huge variance
        },
    }
    with patch("ai.nodes.po_matcher_agent.settings") as mock_settings:
        mock_settings.po_tolerance_pct = 2.0
        with patch("ai.nodes.po_matcher_agent.load_prompt", return_value="prompt {invoice_line_items} {po_line_items} {tolerance_exceptions} {total_variance_pct}"):
            result = po_matcher_agent(state, bedrock_client=bedrock)

    assert result["po_match_result"]["matched"] is False
    assert result["po_match_result"]["explanation"] is not None


# ── _compute_line_variance helper tests ──────────────────────────────────────

def test_compute_line_variance_exact_match():
    assert _compute_line_variance(1000.0, 1000.0) == 0.0


def test_compute_line_variance_20_pct():
    assert abs(_compute_line_variance(1200.0, 1000.0) - 20.0) < 0.01


def test_compute_line_variance_po_zero():
    assert _compute_line_variance(0.0, 0.0) == 0.0
    assert _compute_line_variance(100.0, 0.0) == 100.0


# ── _match_line_items helper tests ────────────────────────────────────────────

def test_match_line_items_all_within_tolerance():
    invoice = [{"description": "A", "amount": 100.5}]
    po = [{"description": "A", "amount": 100.0}]
    exceptions, total = _match_line_items(invoice, po, tolerance_pct=2.0)
    assert exceptions == []
    assert total < 2.0


def test_match_line_items_returns_exception_for_variance():
    invoice = [{"description": "A", "amount": 150.0}]
    po = [{"description": "A", "amount": 100.0}]
    exceptions, total = _match_line_items(invoice, po, tolerance_pct=2.0)
    assert len(exceptions) == 1
    assert exceptions[0]["variance_pct"] == 50.0
