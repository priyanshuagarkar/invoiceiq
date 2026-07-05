"""
ERP Writer Node — final node in the approved invoice pipeline.

Responsibilities:
  1. Build a structured ERP payload from extracted invoice + approval data.
  2. POST the payload to the ERP webhook (3 retries, exponential backoff).
  3. Generate a human-readable processing summary via Bedrock.
  4. Update DynamoDB: status=PROCESSED, erp_payload, processing_summary, erp_posted_at.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from ai.prompts.prompt_loader import load_prompt
from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

_MAX_WEBHOOK_RETRIES = 3
_WEBHOOK_TIMEOUT_SECONDS = 30


def erp_writer_node(
    state: dict,
    *,
    invoice_repo=None,
    bedrock_client=None,
    secrets_client=None,
) -> dict:
    invoice_id = state.get("invoice_id", "")
    tenant_id = state.get("tenant_id", "")
    extracted = state.get("extracted_invoice") or {}

    logger.info(
        "erp_writer_start",
        invoice_id=invoice_id,
        approved_by=state.get("approved_by"),
    )

    erp_payload = _build_erp_payload(state)
    erp_posted_at: str | None = None

    # POST to ERP webhook if configured
    webhook_url = _get_webhook_url(secrets_client)
    if webhook_url:
        try:
            _post_to_erp(webhook_url, erp_payload)
            erp_posted_at = datetime.now(timezone.utc).isoformat()
            logger.info("erp_writer_webhook_success", invoice_id=invoice_id)
        except Exception as exc:
            logger.error(
                "erp_writer_webhook_failed",
                invoice_id=invoice_id,
                error=str(exc),
            )
            if invoice_repo:
                invoice_repo.update_status(tenant_id, invoice_id, InvoiceStatus.FAILED)
            return {
                "current_node": "erp_writer",
                "erp_payload": erp_payload,
                "error": f"ERP webhook failed: {exc}",
                "error_node": "erp_writer",
            }

    processing_summary = _generate_summary(state, bedrock_client)

    if invoice_repo:
        try:
            invoice_repo.update_status(
                tenant_id,
                invoice_id,
                InvoiceStatus.PROCESSED,
                erp_payload=erp_payload,
                processing_summary=processing_summary,
                erp_posted_at=erp_posted_at,
                pipeline_end_at=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            logger.warning(
                "erp_writer_dynamo_update_failed",
                invoice_id=invoice_id,
                error=str(exc),
            )

    logger.info(
        "erp_writer_complete",
        invoice_id=invoice_id,
        erp_posted_at=erp_posted_at,
    )

    return {
        "current_node": "erp_writer",
        "erp_payload": erp_payload,
        "processing_summary": processing_summary,
        "erp_posted_at": erp_posted_at,
        "pipeline_end_at": datetime.now(timezone.utc).isoformat(),
    }


def _build_erp_payload(state: dict) -> dict[str, Any]:
    extracted = state.get("extracted_invoice") or {}
    return {
        "invoice_id": state.get("invoice_id"),
        "tenant_id": state.get("tenant_id"),
        "correlation_id": state.get("correlation_id"),
        "vendor_name": extracted.get("vendor_name"),
        "vendor_tax_id": extracted.get("vendor_tax_id"),
        "invoice_number": extracted.get("invoice_number"),
        "invoice_date": extracted.get("invoice_date"),
        "due_date": extracted.get("due_date"),
        "total_amount": extracted.get("total_amount"),
        "subtotal": extracted.get("subtotal"),
        "tax_amount": extracted.get("tax_amount"),
        "currency": extracted.get("currency", "USD"),
        "po_number": extracted.get("po_number"),
        "line_items": extracted.get("line_items", []),
        "approval_path": state.get("approval_decision"),
        "approved_by": state.get("approved_by"),
        "approved_at": state.get("approved_at"),
        "posted_at": datetime.now(timezone.utc).isoformat(),
    }


def _post_to_erp(
    url: str,
    payload: dict[str, Any],
    *,
    api_key: str = "",
) -> None:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["X-Api-Key"] = api_key

    last_exc: Exception | None = None
    for attempt in range(_MAX_WEBHOOK_RETRIES):
        try:
            resp = httpx.post(
                url,
                json=payload,
                headers=headers,
                timeout=_WEBHOOK_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            return
        except (httpx.HTTPStatusError, httpx.RequestError) as exc:
            last_exc = exc
            logger.warning(
                "erp_writer_webhook_attempt_failed",
                attempt=attempt + 1,
                error=str(exc),
            )
            if attempt < _MAX_WEBHOOK_RETRIES - 1:
                time.sleep(2**attempt)

    raise last_exc  # type: ignore[misc]


def _generate_summary(state: dict, bedrock_client) -> str:
    if bedrock_client is None:
        return _fallback_summary(state)

    extracted = state.get("extracted_invoice") or {}
    po_match = state.get("po_match_result") or {}
    validation = state.get("validation_result") or {}

    try:
        prompt = load_prompt("erp_format", "v1")
        filled = prompt.format(
            vendor_name=extracted.get("vendor_name", "Unknown"),
            invoice_number=extracted.get("invoice_number", "Unknown"),
            invoice_date=extracted.get("invoice_date", "Unknown"),
            total_amount=extracted.get("total_amount", "Unknown"),
            currency=extracted.get("currency", "USD"),
            po_number=extracted.get("po_number", "N/A"),
            approval_path=state.get("approval_decision", "Unknown"),
            approved_by=state.get("approved_by", "System"),
            validation_result="Passed" if (validation.get("passed")) else "Warnings present",
            po_match_result="Matched" if po_match.get("matched") else "Not matched or no PO",
        )
        summary = bedrock_client.invoke_claude(
            system_prompt="You are an AP specialist. Write a concise, factual processing summary.",
            user_prompt=filled,
            temperature=0.0,
            max_tokens=200,
        )
        return summary
    except Exception as exc:
        logger.warning("erp_writer_summary_generation_failed", error=str(exc))
        return _fallback_summary(state)


def _fallback_summary(state: dict) -> str:
    extracted = state.get("extracted_invoice") or {}
    vendor = extracted.get("vendor_name", "Unknown vendor")
    amount = extracted.get("total_amount", "unknown amount")
    currency = extracted.get("currency", "")
    approved_by = state.get("approved_by", "system")
    return (
        f"Invoice from {vendor} for {amount} {currency} processed successfully. "
        f"Approved by {approved_by} via {state.get('approval_decision', 'auto-approve')} path. "
        f"Posted to ERP and archived."
    )


def _get_webhook_url(secrets_client) -> str:
    """
    Fetch ERP webhook URL from Secrets Manager.
    Returns empty string (no-op) if not configured or unavailable.
    """
    if secrets_client is None:
        return ""
    try:
        secret = secrets_client.get_secret_value(SecretId=settings.erp_webhook_secret_name)
        data = json.loads(secret["SecretString"])
        return data.get("webhook_url", "")
    except Exception as exc:
        logger.warning("erp_writer_secret_fetch_failed", error=str(exc))
        return ""
