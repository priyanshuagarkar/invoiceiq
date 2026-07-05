"""
Validation Agent Node — third node in the LangGraph invoice pipeline.

Two-phase validation:
  Phase 1 — Deterministic rule checks (no LLM involved):
    - Required fields present
    - Amounts positive and consistent
    - Dates valid and in correct order
    - Currency is ISO 4217
    - Line items sum matches subtotal

  Phase 2 — LLM explanation (LLM does NOT make pass/fail decision):
    - If any rules failed, call Claude to write a human-readable explanation
    - This explanation is shown to the AP team for manual review

Design:
  - All business decisions are deterministic and testable.
  - The LLM only explains; it never decides.
  - Failures update DynamoDB with failed_rules for the approval router to consume.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime

from ai.clients.bedrock_client import BedrockClient, get_bedrock_client
from ai.graph.state import InvoiceGraphState, ValidationResultState
from ai.prompts.prompt_loader import load_prompt
from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

# ISO 4217 currency codes — extended subset covering common business currencies
_VALID_CURRENCIES = {
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BRL",
    "BSD", "BTN", "BWP", "BYR", "BZD", "CAD", "CDF", "CHF", "CLP", "CNY",
    "COP", "CRC", "CUP", "CVE", "CZK", "DJF", "DKK", "DOP", "DZD", "EGP",
    "ERN", "ETB", "EUR", "FJD", "FKP", "GBP", "GEL", "GHS", "GIP", "GMD",
    "GNF", "GTQ", "GYD", "HKD", "HNL", "HRK", "HTG", "HUF", "IDR", "ILS",
    "INR", "IQD", "IRR", "ISK", "JMD", "JOD", "JPY", "KES", "KGS", "KHR",
    "KMF", "KPW", "KRW", "KWD", "KYD", "KZT", "LAK", "LBP", "LKR", "LRD",
    "LSL", "LYD", "MAD", "MDL", "MGA", "MKD", "MMK", "MNT", "MOP", "MRO",
    "MUR", "MVR", "MWK", "MXN", "MYR", "MZN", "NAD", "NGN", "NIO", "NOK",
    "NPR", "NZD", "OMR", "PAB", "PEN", "PGK", "PHP", "PKR", "PLN", "PYG",
    "QAR", "RON", "RSD", "RUB", "RWF", "SAR", "SBD", "SCR", "SDG", "SEK",
    "SGD", "SHP", "SLL", "SOS", "SRD", "STD", "SVC", "SYP", "SZL", "THB",
    "TJS", "TMT", "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH", "UGX",
    "USD", "UYU", "UZS", "VEF", "VND", "VUV", "WST", "XAF", "XCD", "XOF",
    "XPF", "YER", "ZAR", "ZMW", "ZWL",
}

_AMOUNT_TOLERANCE = 0.02  # 2% tolerance for line item sum checks


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _amounts_match(a: float | None, b: float | None) -> bool:
    """Return True if both amounts are within _AMOUNT_TOLERANCE of each other."""
    if a is None or b is None:
        return True  # can't check — not a failure
    if b == 0:
        return a == 0
    return abs(a - b) / abs(b) <= _AMOUNT_TOLERANCE


# ── Rule definitions ──────────────────────────────────────────────────────────


def _check_vendor_name(inv: dict) -> str | None:
    if not inv.get("vendor_name"):
        return "VENDOR_NAME_MISSING"
    return None


def _check_invoice_number(inv: dict) -> str | None:
    if not inv.get("invoice_number"):
        return "INVOICE_NUMBER_MISSING"
    return None


def _check_total_amount(inv: dict) -> str | None:
    total = inv.get("total_amount")
    if total is None:
        return "TOTAL_AMOUNT_MISSING"
    if total <= 0:
        return "TOTAL_AMOUNT_NOT_POSITIVE"
    return None


def _check_invoice_date(inv: dict) -> str | None:
    raw = inv.get("invoice_date")
    if not raw:
        return None  # warning, not a hard failure
    if _parse_date(raw) is None:
        return "INVOICE_DATE_INVALID"
    return None


def _check_due_date(inv: dict) -> str | None:
    inv_date = _parse_date(inv.get("invoice_date"))
    due_date = _parse_date(inv.get("due_date"))
    if inv_date and due_date and due_date < inv_date:
        return "DUE_DATE_BEFORE_INVOICE_DATE"
    return None


def _check_currency(inv: dict) -> str | None:
    currency = inv.get("currency")
    if not currency:
        return None  # warning, not a hard failure
    if currency.upper() not in _VALID_CURRENCIES:
        return "CURRENCY_INVALID"
    return None


def _check_line_items_subtotal(inv: dict) -> str | None:
    line_items = inv.get("line_items") or []
    subtotal = inv.get("subtotal")
    if not line_items or subtotal is None:
        return None
    items_sum = sum(float(item.get("amount", 0)) for item in line_items)
    if not _amounts_match(items_sum, subtotal):
        return "LINE_ITEMS_SUBTOTAL_MISMATCH"
    return None


def _check_total_consistency(inv: dict) -> str | None:
    subtotal = inv.get("subtotal")
    tax = inv.get("tax_amount")
    total = inv.get("total_amount")
    if subtotal is None or total is None:
        return None
    expected = (subtotal or 0) + (tax or 0)
    if not _amounts_match(expected, total):
        return "TOTAL_AMOUNT_MISMATCH"
    return None


_ALL_RULES = [
    _check_vendor_name,
    _check_invoice_number,
    _check_total_amount,
    _check_invoice_date,
    _check_due_date,
    _check_currency,
    _check_line_items_subtotal,
    _check_total_consistency,
]

_WARNING_RULES_NAMES = {"INVOICE_DATE_INVALID", "CURRENCY_INVALID"}


def run_validation_rules(extracted_invoice: dict) -> tuple[list[str], list[str]]:
    """
    Run all deterministic validation rules.
    Returns (failed_rules, warnings).
    """
    failed: list[str] = []
    warnings: list[str] = []

    for rule_fn in _ALL_RULES:
        result = rule_fn(extracted_invoice)
        if result:
            if result in _WARNING_RULES_NAMES:
                warnings.append(result)
            else:
                failed.append(result)

    return failed, warnings


# ── Node ──────────────────────────────────────────────────────────────────────


def validation_agent(
    state: InvoiceGraphState,
    *,
    bedrock_client: BedrockClient | None = None,
    invoice_repo: InvoiceRepository | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node: deterministic validation + LLM explanation.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    extracted_invoice = state.get("extracted_invoice") or {}

    if bedrock_client is None:
        bedrock_client = get_bedrock_client()

    logger.info(
        "validation_agent_start",
        invoice_id=invoice_id,
        tenant_id=tenant_id,
    )

    # ── Phase 1: Deterministic rule checks ───────────────────────────────────
    failed_rules, warnings = run_validation_rules(extracted_invoice)
    passed = len(failed_rules) == 0

    logger.info(
        "validation_rules_complete",
        invoice_id=invoice_id,
        passed=passed,
        failed_rules=failed_rules,
        warnings=warnings,
    )

    # ── Phase 2: LLM explanation (only when there are failures or warnings) ──
    explanation: str | None = None
    if not passed or warnings:
        try:
            prompt_template = load_prompt("validation", "v1")
            explanation_prompt = prompt_template.replace(
                "{extracted_invoice}", json.dumps(extracted_invoice, indent=2)
            ).replace(
                "{failed_rules}", json.dumps(failed_rules)
            ).replace(
                "{warnings}", json.dumps(warnings)
            )

            explanation = bedrock_client.invoke_claude(
                system_prompt=(
                    "You are a senior accounts payable auditor. "
                    "Write concise, factual explanations of invoice validation issues."
                ),
                user_prompt=explanation_prompt,
                temperature=0.2,
                max_tokens=256,
            )
        except Exception as exc:
            logger.warning(
                "validation_explanation_failed",
                invoice_id=invoice_id,
                error=str(exc),
            )
            explanation = f"Validation failed with rules: {', '.join(failed_rules)}"
    else:
        explanation = "All validation checks passed."

    validation_result: ValidationResultState = {
        "passed": passed,
        "failed_rules": failed_rules,
        "warnings": warnings,
        "explanation": explanation,
    }

    # ── Update DynamoDB ───────────────────────────────────────────────────────
    if invoice_repo:
        try:
            extra: dict = {
                "validation_result": json.dumps(validation_result),
                "failed_rules": failed_rules,
            }
            invoice_repo.update_status(
                tenant_id=tenant_id,
                invoice_id=invoice_id,
                new_status=InvoiceStatus.VALIDATING,
                extra_attrs=extra,
            )
        except Exception as exc:
            logger.warning(
                "validation_agent_db_update_failed",
                invoice_id=invoice_id,
                error=str(exc),
            )

    logger.info(
        "validation_agent_complete",
        invoice_id=invoice_id,
        passed=passed,
        explanation_length=len(explanation) if explanation else 0,
    )

    return {
        **state,
        "current_node": "validation_agent",
        "validation_result": validation_result,
        "failed_rules": failed_rules,
        "warnings": warnings,
    }
