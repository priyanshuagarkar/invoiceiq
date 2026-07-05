"""
Extraction Agent Node — second node in the LangGraph invoice pipeline.

Pipeline:
  1. Load extraction prompt from ai/prompts/extraction_v1.md
  2. Compress Textract fields to < 1,500 tokens
  3. Call Bedrock (Claude 3.5 Sonnet) with tool_use for structured output
  4. Validate the returned dict against InvoiceExtraction Pydantic model
  5. On JSON/validation failure: invoke correction prompt → retry up to 2 times
  6. On all retries exhausted: raise LLMExtractionError
  7. Update InvoiceGraphState and DynamoDB status

The extraction decision (which fields to set) is made entirely by the LLM.
This node never guesses, infers, or fills in missing data.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from pydantic import ValidationError

from ai.clients.bedrock_client import (
    INVOICE_EXTRACTION_SCHEMA,
    BedrockClient,
    get_bedrock_client,
)
from ai.graph.state import InvoiceGraphState
from ai.prompts.prompt_loader import load_prompt
from app.core.exceptions import LLMExtractionError
from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceExtraction, InvoiceStatus

logger = get_logger(__name__)

_MAX_RETRIES = 2
_MAX_FIELD_TOKENS = 1_500  # hard cap on Textract field injection size
_TOOL_NAME = "extract_invoice"
_TOOL_DESCRIPTION = (
    "Extract all structured fields from an invoice document. "
    "Return null for any field not present in the document."
)


def _compress_textract_fields(fields: list[dict] | None) -> str:
    """
    Convert Textract fields to a compact text representation.
    Truncates to _MAX_FIELD_TOKENS approximate chars to stay within context.
    """
    if not fields:
        return "(no fields detected)"

    lines = []
    char_budget = _MAX_FIELD_TOKENS * 4  # ~4 chars per token estimate

    for field in fields:
        label = field.get("label", "")
        value = field.get("value", "")
        conf = field.get("confidence", 0.0)

        if not value:
            continue

        line = f"{label}: {value} (conf={conf:.2f})"
        if sum(len(l) for l in lines) + len(line) > char_budget:
            lines.append("... (truncated)")
            break
        lines.append(line)

    return "\n".join(lines)


def _build_correction_prompt(prior_error: str) -> str:
    return (
        f"Your previous extraction attempt failed with the following error:\n\n"
        f"{prior_error}\n\n"
        "Please try again using the extract_invoice tool. "
        "Remember: set fields to null if the value is not present in the document. "
        "Do not fabricate or guess missing values."
    )


def extraction_agent(
    state: InvoiceGraphState,
    *,
    bedrock_client: BedrockClient | None = None,
    invoice_repo: InvoiceRepository | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node for LLM-powered invoice field extraction.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    textract_fields = state.get("textract_fields")

    if bedrock_client is None:
        bedrock_client = get_bedrock_client()

    logger.info(
        "extraction_agent_start",
        invoice_id=invoice_id,
        tenant_id=tenant_id,
        field_count=len(textract_fields) if textract_fields else 0,
    )

    # Load versioned prompt from disk
    system_prompt = load_prompt("extraction", "v1")

    # Inject compressed Textract output into the prompt
    compressed_fields = _compress_textract_fields(textract_fields)
    user_prompt = system_prompt.replace("{textract_fields}", compressed_fields)

    # ── Extraction loop with correction-prompt retry ────────────────────────
    last_error: str = ""
    retry_count = 0
    prior_messages: list[dict] = []

    for attempt in range(1, _MAX_RETRIES + 2):  # attempts: 1, 2, 3
        try:
            if attempt > 1:
                # Add prior assistant response and correction prompt to messages
                correction = _build_correction_prompt(last_error)
                user_prompt_for_attempt = correction
            else:
                user_prompt_for_attempt = user_prompt

            raw_result = bedrock_client.invoke_with_tool(
                system_prompt=system_prompt if attempt == 1 else "",
                user_prompt=user_prompt_for_attempt,
                tool_name=_TOOL_NAME,
                tool_description=_TOOL_DESCRIPTION,
                tool_schema=INVOICE_EXTRACTION_SCHEMA,
                temperature=0.0,
                prior_messages=prior_messages if attempt > 1 else None,
            )

            # Validate against Pydantic schema — raises ValidationError on bad data
            extraction = InvoiceExtraction(**raw_result)
            extraction_confidence = raw_result.get("extraction_confidence", 0.5)

            logger.info(
                "extraction_agent_success",
                invoice_id=invoice_id,
                attempt=attempt,
                confidence=extraction_confidence,
                vendor_name=extraction.vendor_name,
                total_amount=extraction.total_amount,
            )

            # ── Update DynamoDB status → VALIDATING ───────────────────────
            if invoice_repo:
                invoice_repo.update_status(
                    tenant_id=tenant_id,
                    invoice_id=invoice_id,
                    new_status=InvoiceStatus.VALIDATING,
                    extra_attrs={
                        "extraction_confidence": extraction_confidence,
                        "vendor_name": extraction.vendor_name or "",
                        "invoice_number": extraction.invoice_number or "",
                        "total_amount": extraction.total_amount or 0,
                        "currency": extraction.currency or "",
                        "invoice_date": extraction.invoice_date or "",
                        "due_date": extraction.due_date or "",
                        "po_number": extraction.po_number or "",
                    },
                )

            return {
                **state,
                "current_node": "extraction_agent",
                "extracted_invoice": extraction.model_dump(),
                "extraction_confidence": extraction_confidence,
                "extraction_retry_count": retry_count,
                "error": None,
            }

        except (ValidationError, json.JSONDecodeError, KeyError, TypeError) as exc:
            last_error = str(exc)
            retry_count += 1
            logger.warning(
                "extraction_agent_parse_failure",
                invoice_id=invoice_id,
                attempt=attempt,
                error=last_error,
            )

            if attempt >= _MAX_RETRIES + 1:
                break

            # Build prior messages for the correction prompt on next iteration
            if attempt == 1:
                prior_messages = [
                    {"role": "user", "content": user_prompt},
                    {
                        "role": "assistant",
                        "content": f"I attempted extraction but encountered: {last_error}",
                    },
                ]

    # All retries exhausted
    logger.error(
        "extraction_agent_failed",
        invoice_id=invoice_id,
        total_retries=retry_count,
        last_error=last_error,
    )

    if invoice_repo:
        try:
            invoice_repo.update_status(
                tenant_id=tenant_id,
                invoice_id=invoice_id,
                new_status=InvoiceStatus.FAILED,
                extra_attrs={"error_message": f"Extraction failed: {last_error}"},
            )
        except Exception:
            pass

    return {
        **state,
        "current_node": "extraction_agent",
        "extracted_invoice": None,
        "extraction_confidence": 0.0,
        "extraction_retry_count": retry_count,
        "error": f"LLM extraction failed after {retry_count} retries: {last_error}",
        "error_node": "extraction_agent",
    }
