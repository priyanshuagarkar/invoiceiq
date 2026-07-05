"""
PO Matcher Agent — 3-way invoice/PO matching with tolerance.

Matching logic:
  1. If no po_number on invoice → matched=False, no exception
  2. If po_number on invoice but PO not found → exception (UNKNOWN_PO)
  3. If PO found → compare invoice line items vs PO line items
     - Per-line variance = abs(invoice_amount - po_amount) / po_amount
     - Flag lines where variance > tolerance_pct
  4. Compute total_variance_pct across all matched lines
  5. LLM generates explanation for any exceptions (optional; errors are handled gracefully)

The matching decision is entirely deterministic.
The LLM only produces a human-readable explanation.
"""

from __future__ import annotations

import json
from typing import Any

from ai.clients.bedrock_client import BedrockClient, get_bedrock_client
from ai.graph.state import InvoiceGraphState, POMatchResultState
from ai.prompts.prompt_loader import load_prompt
from app.core.config import settings
from app.core.logging import get_logger
from app.repositories.po_repository import PORepository
from app.schemas.po import PORecord

logger = get_logger(__name__)


def _compute_line_variance(
    invoice_amount: float,
    po_amount: float,
) -> float:
    """Return variance as a percentage (0–100)."""
    if po_amount == 0:
        return 0.0 if invoice_amount == 0 else 100.0
    return abs(invoice_amount - po_amount) / abs(po_amount) * 100


def _match_line_items(
    invoice_lines: list[dict[str, Any]],
    po_lines: list[dict[str, Any]],
    tolerance_pct: float,
) -> tuple[list[dict[str, Any]], float]:
    """
    Match invoice lines to PO lines by position or description similarity.
    Returns (tolerance_exceptions, total_variance_pct).
    """
    exceptions: list[dict[str, Any]] = []
    variances: list[float] = []

    # Simple positional matching for now
    for i, inv_line in enumerate(invoice_lines):
        inv_amount = float(inv_line.get("amount", 0))

        if i < len(po_lines):
            po_line = po_lines[i]
            po_amount = float(po_line.get("amount", 0))
            variance = _compute_line_variance(inv_amount, po_amount)
            variances.append(variance)

            if variance > tolerance_pct:
                exceptions.append({
                    "line_index": i,
                    "invoice_description": inv_line.get("description", ""),
                    "po_description": po_line.get("description", ""),
                    "invoice_amount": inv_amount,
                    "po_amount": po_amount,
                    "variance_pct": round(variance, 2),
                })
        else:
            # Invoice line has no corresponding PO line
            variances.append(100.0)
            exceptions.append({
                "line_index": i,
                "invoice_description": inv_line.get("description", ""),
                "po_description": None,
                "invoice_amount": inv_amount,
                "po_amount": None,
                "variance_pct": 100.0,
            })

    total_variance = sum(variances) / len(variances) if variances else 0.0
    return exceptions, round(total_variance, 2)


def po_matcher_agent(
    state: InvoiceGraphState,
    *,
    po_repo: PORepository | None = None,
    bedrock_client: BedrockClient | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node: 3-way PO matching.
    Uses po_record from state if already fetched by po_rag_node.
    Falls back to DynamoDB lookup if po_repo is provided.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    extracted = state.get("extracted_invoice") or {}
    po_number = extracted.get("po_number") or ""

    logger.info(
        "po_matcher_start",
        invoice_id=invoice_id,
        po_number=po_number or "(none)",
    )

    if not po_number:
        return {
            **state,
            "current_node": "po_matcher",
            "po_match_result": {
                "matched": False,
                "po_number": None,
                "tolerance_exceptions": [],
                "total_variance_pct": None,
                "explanation": "No PO number on invoice — skipping PO matching.",
            },
        }

    # Use cached po_record from state (populated by po_rag_node) or look up now
    po_record_dict = state.get("po_record")
    po_record: PORecord | None = None

    if po_record_dict:
        try:
            po_record = PORecord(**po_record_dict)
        except Exception:
            po_record = None

    if not po_record and po_repo:
        po_record = po_repo.get_by_po_number(tenant_id=tenant_id, po_number=po_number)

    if not po_record:
        logger.warning("po_matcher_po_not_found", invoice_id=invoice_id, po_number=po_number)
        return {
            **state,
            "current_node": "po_matcher",
            "po_match_result": {
                "matched": False,
                "po_number": po_number,
                "tolerance_exceptions": [{"rule": "UNKNOWN_PO", "po_number": po_number}],
                "total_variance_pct": None,
                "explanation": f"Purchase order {po_number} was not found in the system.",
            },
        }

    # ── 3-way match ──────────────────────────────────────────────────────────
    tolerance = settings.po_tolerance_pct
    invoice_lines = extracted.get("line_items") or []
    po_lines = [li.model_dump() for li in po_record.line_items]

    exceptions, total_variance = _match_line_items(invoice_lines, po_lines, tolerance)
    matched = len(exceptions) == 0

    logger.info(
        "po_matcher_complete",
        invoice_id=invoice_id,
        po_number=po_number,
        matched=matched,
        exception_count=len(exceptions),
        total_variance_pct=total_variance,
    )

    # ── LLM explanation for exceptions ───────────────────────────────────────
    explanation: str | None = None
    if exceptions:
        explanation = _generate_explanation(
            invoice_lines=invoice_lines,
            po_lines=po_lines,
            exceptions=exceptions,
            total_variance=total_variance,
            bedrock_client=bedrock_client or get_bedrock_client(),
        )

    if not exceptions:
        explanation = f"Invoice matches PO {po_number} within {tolerance}% tolerance."

    result: POMatchResultState = {
        "matched": matched,
        "po_number": po_number,
        "tolerance_exceptions": exceptions,
        "total_variance_pct": total_variance if exceptions else None,
        "explanation": explanation,
    }

    return {**state, "current_node": "po_matcher", "po_match_result": result}


def _generate_explanation(
    invoice_lines: list[dict],
    po_lines: list[dict],
    exceptions: list[dict],
    total_variance: float,
    bedrock_client: BedrockClient,
) -> str:
    try:
        prompt_template = load_prompt("po_mismatch", "v1")
        user_prompt = (
            prompt_template
            .replace("{invoice_line_items}", json.dumps(invoice_lines, indent=2))
            .replace("{po_line_items}", json.dumps(po_lines, indent=2))
            .replace("{tolerance_exceptions}", json.dumps(exceptions, indent=2))
            .replace("{total_variance_pct}", str(total_variance))
        )
        return bedrock_client.invoke_claude(
            system_prompt=(
                "You are a senior AP auditor specialising in three-way matching."
            ),
            user_prompt=user_prompt,
            temperature=0.1,
            max_tokens=256,
        )
    except Exception as exc:
        logger.warning("po_matcher_explanation_failed", error=str(exc))
        return f"PO match failed: {len(exceptions)} line(s) exceed {settings.po_tolerance_pct}% tolerance."
