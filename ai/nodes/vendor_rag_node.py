"""
Vendor RAG Node — fetches vendor context before validation.

Reads `extracted_invoice.vendor_name` from state, runs hybrid semantic search
against the vendor knowledge base, and writes the best matching vendor record
to `vendor_record` in the graph state.

This node is non-blocking: if no vendor is found (new vendor) or search fails,
the pipeline continues with `vendor_record = None`. Downstream nodes handle
the missing-vendor case.
"""

from __future__ import annotations

from ai.graph.state import InvoiceGraphState
from app.core.logging import get_logger
from app.repositories.vendor_repository import VendorRepository

logger = get_logger(__name__)


def vendor_rag_node(
    state: InvoiceGraphState,
    *,
    vendor_repo: VendorRepository | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node: retrieve vendor record via semantic search.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    extracted = state.get("extracted_invoice") or {}
    vendor_name = extracted.get("vendor_name") or ""

    if not vendor_name:
        logger.info("vendor_rag_no_vendor_name", invoice_id=invoice_id)
        return {**state, "current_node": "vendor_rag", "vendor_record": None}

    if vendor_repo is None:
        logger.warning("vendor_rag_no_repo_injected", invoice_id=invoice_id)
        return {**state, "current_node": "vendor_rag", "vendor_record": None}

    try:
        results = vendor_repo.semantic_search(
            tenant_id=tenant_id,
            query=vendor_name,
            limit=1,
            active_only=True,
        )
        vendor_record = results[0].model_dump() if results else None

        logger.info(
            "vendor_rag_complete",
            invoice_id=invoice_id,
            vendor_name=vendor_name,
            found=vendor_record is not None,
        )
        return {**state, "current_node": "vendor_rag", "vendor_record": vendor_record}

    except Exception as exc:
        logger.warning(
            "vendor_rag_search_failed",
            invoice_id=invoice_id,
            vendor_name=vendor_name,
            error=str(exc),
        )
        return {**state, "current_node": "vendor_rag", "vendor_record": None}
