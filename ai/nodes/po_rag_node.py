"""
PO RAG Node — fetches PO context before validation.

Reads `extracted_invoice.po_number` from state, looks up the PO record in
DynamoDB, and writes it to `po_record` in the graph state.

This node is non-blocking: invoices without a PO number are valid (e.g.
service invoices, direct purchases). If the PO is not found, the pipeline
continues with `po_record = None`.
"""

from __future__ import annotations

from ai.graph.state import InvoiceGraphState
from app.core.logging import get_logger
from app.repositories.po_repository import PORepository

logger = get_logger(__name__)


def po_rag_node(
    state: InvoiceGraphState,
    *,
    po_repo: PORepository | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node: retrieve PO record from DynamoDB by po_number.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    extracted = state.get("extracted_invoice") or {}
    po_number = extracted.get("po_number") or ""

    if not po_number:
        logger.info("po_rag_no_po_number", invoice_id=invoice_id)
        return {**state, "current_node": "po_rag", "po_record": None}

    if po_repo is None:
        logger.warning("po_rag_no_repo_injected", invoice_id=invoice_id)
        return {**state, "current_node": "po_rag", "po_record": None}

    try:
        po = po_repo.get_by_po_number(tenant_id=tenant_id, po_number=po_number)
        po_record = po.model_dump() if po else None

        logger.info(
            "po_rag_complete",
            invoice_id=invoice_id,
            po_number=po_number,
            found=po_record is not None,
        )
        return {**state, "current_node": "po_rag", "po_record": po_record}

    except Exception as exc:
        logger.warning(
            "po_rag_lookup_failed",
            invoice_id=invoice_id,
            po_number=po_number,
            error=str(exc),
        )
        return {**state, "current_node": "po_rag", "po_record": None}
