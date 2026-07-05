"""
Unit tests for ai/nodes/validation_agent.py.

Tests are structured around the deterministic validation rules.
For each rule there is one test that triggers a failure and one that passes.
The LLM explanation call (invoke_claude) is mocked in all tests.

Test matrix:
  1.  VENDOR_NAME_MISSING — none or empty string
  2.  VENDOR_NAME_PRESENT — valid vendor name
  3.  INVOICE_NUMBER_MISSING — none
  4.  INVOICE_NUMBER_PRESENT — valid invoice number
  5.  TOTAL_AMOUNT_MISSING — none
  6.  TOTAL_AMOUNT_NOT_POSITIVE — zero and negative
  7.  TOTAL_AMOUNT_VALID — positive amount
  8.  INVOICE_DATE_INVALID — bad date string
  9.  INVOICE_DATE_VALID — correct ISO 8601 date
  10. DUE_DATE_BEFORE_INVOICE_DATE — due date < invoice date
  11. DUE_DATE_AFTER_INVOICE_DATE — valid order
  12. CURRENCY_INVALID — unknown code
  13. CURRENCY_VALID — known ISO 4217 code
  14. LINE_ITEMS_SUBTOTAL_MISMATCH — items sum != subtotal
  15. LINE_ITEMS_SUBTOTAL_MATCH — within tolerance
  16. TOTAL_AMOUNT_MISMATCH — subtotal + tax != total
  17. TOTAL_AMOUNT_CONSISTENT — adds up correctly
  18. All-passing invoice — validation result passed=True, no LLM call
  19. Warning rules appear in warnings not failed_rules
  20. Validation agent node updates state correctly
  21. LLM explanation failure is handled gracefully
  22. DynamoDB repo update_status called on every run
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ai.nodes.validation_agent import (
    _amounts_match,
    _check_currency,
    _check_due_date,
    _check_invoice_date,
    _check_invoice_number,
    _check_line_items_subtotal,
    _check_total_amount,
    _check_total_consistency,
    _check_vendor_name,
    run_validation_rules,
    validation_agent,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

COMPLETE_INVOICE = {
    "vendor_name": "Acme Corp",
    "invoice_number": "INV-2024-001",
    "invoice_date": "2024-01-15",
    "due_date": "2024-02-15",
    "currency": "USD",
    "subtotal": 1000.0,
    "tax_amount": 80.0,
    "total_amount": 1080.0,
    "line_items": [
        {"description": "Consulting", "amount": 1000.0},
    ],
}

BASE_STATE = {
    "invoice_id": "inv-001",
    "tenant_id": "tenant-abc",
    "correlation_id": "corr-xyz",
    "extracted_invoice": COMPLETE_INVOICE,
}


def _make_bedrock(explanation: str = "All checks passed."):
    client = MagicMock()
    client.invoke_claude.return_value = explanation
    return client


# ── Rule: VENDOR_NAME_MISSING ─────────────────────────────────────────────────


def test_vendor_name_missing_triggers_failure():
    assert _check_vendor_name({"vendor_name": None}) == "VENDOR_NAME_MISSING"
    assert _check_vendor_name({"vendor_name": ""}) == "VENDOR_NAME_MISSING"


def test_vendor_name_present_passes():
    assert _check_vendor_name({"vendor_name": "Acme Corp"}) is None


# ── Rule: INVOICE_NUMBER_MISSING ──────────────────────────────────────────────


def test_invoice_number_missing_triggers_failure():
    assert _check_invoice_number({"invoice_number": None}) == "INVOICE_NUMBER_MISSING"
    assert _check_invoice_number({"invoice_number": ""}) == "INVOICE_NUMBER_MISSING"


def test_invoice_number_present_passes():
    assert _check_invoice_number({"invoice_number": "INV-001"}) is None


# ── Rule: TOTAL_AMOUNT_MISSING / NOT_POSITIVE ─────────────────────────────────


def test_total_amount_missing_triggers_failure():
    assert _check_total_amount({"total_amount": None}) == "TOTAL_AMOUNT_MISSING"


def test_total_amount_zero_triggers_failure():
    assert _check_total_amount({"total_amount": 0}) == "TOTAL_AMOUNT_NOT_POSITIVE"


def test_total_amount_negative_triggers_failure():
    assert _check_total_amount({"total_amount": -100}) == "TOTAL_AMOUNT_NOT_POSITIVE"


def test_total_amount_positive_passes():
    assert _check_total_amount({"total_amount": 0.01}) is None
    assert _check_total_amount({"total_amount": 1000.0}) is None


# ── Rule: INVOICE_DATE_INVALID ────────────────────────────────────────────────


def test_invoice_date_invalid_returns_warning_rule():
    assert _check_invoice_date({"invoice_date": "not-a-date"}) == "INVOICE_DATE_INVALID"
    assert _check_invoice_date({"invoice_date": "32/13/2024"}) == "INVOICE_DATE_INVALID"


def test_invoice_date_valid_passes():
    assert _check_invoice_date({"invoice_date": "2024-01-15"}) is None


def test_invoice_date_missing_passes():
    assert _check_invoice_date({"invoice_date": None}) is None
    assert _check_invoice_date({}) is None


# ── Rule: DUE_DATE_BEFORE_INVOICE_DATE ───────────────────────────────────────


def test_due_date_before_invoice_date_triggers_failure():
    result = _check_due_date({
        "invoice_date": "2024-02-15",
        "due_date": "2024-01-15",  # before invoice_date
    })
    assert result == "DUE_DATE_BEFORE_INVOICE_DATE"


def test_due_date_after_invoice_date_passes():
    assert _check_due_date({
        "invoice_date": "2024-01-15",
        "due_date": "2024-02-15",
    }) is None


def test_due_date_equal_to_invoice_date_passes():
    assert _check_due_date({
        "invoice_date": "2024-01-15",
        "due_date": "2024-01-15",
    }) is None


def test_due_date_missing_skips_check():
    assert _check_due_date({"invoice_date": "2024-01-15", "due_date": None}) is None


# ── Rule: CURRENCY_INVALID ────────────────────────────────────────────────────


def test_currency_invalid_is_a_warning_rule():
    assert _check_currency({"currency": "NOTREAL"}) == "CURRENCY_INVALID"
    assert _check_currency({"currency": "XYZ"}) == "CURRENCY_INVALID"


def test_currency_valid_passes():
    for code in ("USD", "EUR", "GBP", "INR", "JPY", "AUD"):
        assert _check_currency({"currency": code}) is None


def test_currency_missing_passes():
    assert _check_currency({"currency": None}) is None


# ── Rule: LINE_ITEMS_SUBTOTAL_MISMATCH ───────────────────────────────────────


def test_line_items_subtotal_mismatch_triggers_failure():
    result = _check_line_items_subtotal({
        "line_items": [
            {"description": "A", "amount": 100.0},
            {"description": "B", "amount": 200.0},
        ],
        "subtotal": 350.0,  # should be 300
    })
    assert result == "LINE_ITEMS_SUBTOTAL_MISMATCH"


def test_line_items_subtotal_match_passes():
    assert _check_line_items_subtotal({
        "line_items": [
            {"description": "A", "amount": 1000.0},
        ],
        "subtotal": 1000.0,
    }) is None


def test_line_items_within_tolerance_passes():
    # 1% variance — within 2% tolerance
    assert _check_line_items_subtotal({
        "line_items": [{"description": "A", "amount": 1010.0}],
        "subtotal": 1000.0,
    }) is None


def test_line_items_empty_skips_check():
    assert _check_line_items_subtotal({"line_items": [], "subtotal": 1000.0}) is None


def test_line_items_no_subtotal_skips_check():
    assert _check_line_items_subtotal({
        "line_items": [{"description": "A", "amount": 100.0}],
        "subtotal": None,
    }) is None


# ── Rule: TOTAL_AMOUNT_MISMATCH ───────────────────────────────────────────────


def test_total_consistency_mismatch_triggers_failure():
    result = _check_total_consistency({
        "subtotal": 1000.0,
        "tax_amount": 80.0,
        "total_amount": 1200.0,  # should be 1080
    })
    assert result == "TOTAL_AMOUNT_MISMATCH"


def test_total_consistency_match_passes():
    assert _check_total_consistency({
        "subtotal": 1000.0,
        "tax_amount": 80.0,
        "total_amount": 1080.0,
    }) is None


def test_total_consistency_no_tax_passes():
    assert _check_total_consistency({
        "subtotal": 1000.0,
        "tax_amount": None,
        "total_amount": 1000.0,
    }) is None


def test_total_consistency_missing_subtotal_skips():
    assert _check_total_consistency({
        "subtotal": None,
        "tax_amount": 80.0,
        "total_amount": 1080.0,
    }) is None


# ── run_validation_rules integration ─────────────────────────────────────────


def test_run_validation_rules_all_pass():
    failed, warnings = run_validation_rules(COMPLETE_INVOICE)
    assert failed == []
    assert warnings == []


def test_run_validation_rules_multiple_failures():
    bad_invoice = {
        "vendor_name": None,
        "invoice_number": None,
        "total_amount": -5.0,
        "invoice_date": "invalid-date",
        "due_date": None,
        "currency": None,
        "subtotal": None,
        "tax_amount": None,
        "line_items": [],
    }
    failed, warnings = run_validation_rules(bad_invoice)
    assert "VENDOR_NAME_MISSING" in failed
    assert "INVOICE_NUMBER_MISSING" in failed
    assert "TOTAL_AMOUNT_NOT_POSITIVE" in failed
    # INVOICE_DATE_INVALID is a warning, not a failure
    assert "INVOICE_DATE_INVALID" in warnings
    assert "INVOICE_DATE_INVALID" not in failed


def test_run_validation_rules_warning_rules_go_to_warnings():
    inv = {**COMPLETE_INVOICE, "currency": "INVALID_CODE"}
    failed, warnings = run_validation_rules(inv)
    assert "CURRENCY_INVALID" in warnings
    assert "CURRENCY_INVALID" not in failed


# ── validation_agent node tests ────────────────────────────────────────────────


def test_validation_agent_all_pass_no_llm_call():
    bedrock = _make_bedrock()
    state = {**BASE_STATE, "extracted_invoice": COMPLETE_INVOICE}

    with patch("ai.nodes.validation_agent.load_prompt", return_value="prompt"):
        result = validation_agent(state, bedrock_client=bedrock)

    # No LLM call when everything passes (no failures, no warnings)
    bedrock.invoke_claude.assert_not_called()
    assert result["validation_result"]["passed"] is True
    assert result["failed_rules"] == []
    assert result["warnings"] == []


def test_validation_agent_failure_triggers_llm_explanation():
    bedrock = _make_bedrock("Vendor name is missing from the invoice.")
    bad_invoice = {**COMPLETE_INVOICE, "vendor_name": None}
    state = {**BASE_STATE, "extracted_invoice": bad_invoice}

    with patch("ai.nodes.validation_agent.load_prompt", return_value="prompt {extracted_invoice} {failed_rules} {warnings}"):
        result = validation_agent(state, bedrock_client=bedrock)

    bedrock.invoke_claude.assert_called_once()
    assert result["validation_result"]["passed"] is False
    assert "VENDOR_NAME_MISSING" in result["failed_rules"]
    assert result["validation_result"]["explanation"] == "Vendor name is missing from the invoice."


def test_validation_agent_llm_failure_handled_gracefully():
    bedrock = MagicMock()
    bedrock.invoke_claude.side_effect = Exception("Bedrock throttled")
    bad_invoice = {**COMPLETE_INVOICE, "vendor_name": None}
    state = {**BASE_STATE, "extracted_invoice": bad_invoice}

    with patch("ai.nodes.validation_agent.load_prompt", return_value="prompt {extracted_invoice} {failed_rules} {warnings}"):
        result = validation_agent(state, bedrock_client=bedrock)

    # Should still complete; explanation falls back to a string
    assert result["validation_result"] is not None
    assert "VENDOR_NAME_MISSING" in result["failed_rules"]
    assert result["validation_result"]["explanation"] is not None


def test_validation_agent_updates_state_fields():
    bedrock = _make_bedrock()
    state = {**BASE_STATE, "extracted_invoice": COMPLETE_INVOICE}

    with patch("ai.nodes.validation_agent.load_prompt", return_value="prompt"):
        result = validation_agent(state, bedrock_client=bedrock)

    assert result["current_node"] == "validation_agent"
    assert "validation_result" in result
    assert "failed_rules" in result
    assert "warnings" in result


def test_validation_agent_repo_update_called():
    bedrock = _make_bedrock()
    repo = MagicMock()
    state = {**BASE_STATE, "extracted_invoice": {**COMPLETE_INVOICE, "vendor_name": None}}

    with patch("ai.nodes.validation_agent.load_prompt", return_value="prompt {extracted_invoice} {failed_rules} {warnings}"):
        validation_agent(state, bedrock_client=bedrock, invoice_repo=repo)

    repo.update_status.assert_called_once()
    call_kwargs = repo.update_status.call_args.kwargs
    assert call_kwargs["tenant_id"] == "tenant-abc"
    assert call_kwargs["invoice_id"] == "inv-001"


# ── _amounts_match helper ─────────────────────────────────────────────────────


def test_amounts_match_within_tolerance():
    assert _amounts_match(1000.0, 1010.0) is True   # 1% diff — within 2%
    assert _amounts_match(1000.0, 1050.0) is False   # 4.76% diff — over 2%


def test_amounts_match_both_none_returns_true():
    assert _amounts_match(None, None) is True


def test_amounts_match_one_none_returns_true():
    assert _amounts_match(None, 100.0) is True
    assert _amounts_match(100.0, None) is True


def test_amounts_match_both_zero():
    assert _amounts_match(0.0, 0.0) is True
