"""
LangGraph invoice processing pipeline.

Node sequence:
  OCR → Extraction → Vendor RAG → PO RAG → Validation →
  Duplicate Detection → PO Matcher → Approval Router →
  Human Review (optional pause) → ERP Writer

All nodes beyond OCR accept injectable function arguments so they can be
replaced with mocks in unit and integration tests.

Conditional edges:
  After OCR: if error → END (status=OCR_FAILED)
  After Extraction: if error → END (status=FAILED)
  After Validation: always → duplicate_agent
  After Duplicate: if confirmed duplicate → END
  After PO Matcher: always → approval_router
  After Approval Router:
      AUTO_APPROVE → erp_writer
      MANAGER/CFO  → human_review → erp_writer (on approved)
      REJECT       → END
      EXCEPTION    → END
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, StateGraph

from ai.graph.state import InvoiceGraphState
from app.core.logging import get_logger

logger = get_logger(__name__)


# ── Stub Generator ────────────────────────────────────────────────────────────

def _stub_node(name: str):
    """Generate a labelled passthrough stub node for unimplemented milestones."""

    def node(state: InvoiceGraphState) -> InvoiceGraphState:
        logger.info(f"{name}_stub_called", invoice_id=state.get("invoice_id"))
        return {**state, "current_node": name}

    node.__name__ = name
    return node


# ── Conditional Edge Functions ────────────────────────────────────────────────

def _route_after_ocr(state: InvoiceGraphState) -> str:
    if state.get("error") and state.get("error_node") == "ocr_node":
        return END
    return "extraction_agent"


def _route_after_extraction(state: InvoiceGraphState) -> str:
    if state.get("error") and state.get("error_node") == "extraction_agent":
        return END
    return "vendor_rag"


def _route_after_duplicate(state: InvoiceGraphState) -> str:
    dup = state.get("duplicate_result")
    if dup and dup.get("is_duplicate"):
        return END
    return "po_matcher"


def _route_after_approval_router(state: InvoiceGraphState) -> str:
    decision = state.get("approval_decision", "")
    if decision == "AUTO_APPROVE":
        return "erp_writer"
    if decision in ("MANAGER_REVIEW", "CFO_REVIEW"):
        return "human_review"
    return END


def _route_after_human_review(state: InvoiceGraphState) -> str:
    action = state.get("approval_action", "")
    if action == "approved":
        return "erp_writer"
    return END


# ── Graph Builder ─────────────────────────────────────────────────────────────

def build_invoice_graph(
    ocr_node_fn=None,
    extraction_agent_fn=None,
    vendor_rag_fn=None,
    po_rag_fn=None,
    validation_agent_fn=None,
    duplicate_agent_fn=None,
    po_matcher_fn=None,
    approval_router_fn=None,
    human_review_fn=None,
    erp_writer_fn=None,
) -> Any:
    """
    Build the compiled StateGraph.
    Real node functions are injected; unimplemented nodes use stubs.
    """
    builder = StateGraph(InvoiceGraphState)

    builder.add_node("ocr_node", ocr_node_fn or _stub_node("ocr_node"))
    builder.add_node("extraction_agent", extraction_agent_fn or _stub_node("extraction_agent"))
    builder.add_node("vendor_rag", vendor_rag_fn or _stub_node("vendor_rag"))
    builder.add_node("po_rag", po_rag_fn or _stub_node("po_rag"))
    builder.add_node("validation_agent", validation_agent_fn or _stub_node("validation_agent"))
    builder.add_node("duplicate_agent", duplicate_agent_fn or _stub_node("duplicate_agent"))
    builder.add_node("po_matcher", po_matcher_fn or _stub_node("po_matcher"))
    builder.add_node("approval_router", approval_router_fn or _stub_node("approval_router"))
    builder.add_node("human_review", human_review_fn or _stub_node("human_review"))
    builder.add_node("erp_writer", erp_writer_fn or _stub_node("erp_writer"))

    builder.set_entry_point("ocr_node")

    builder.add_conditional_edges("ocr_node", _route_after_ocr)
    builder.add_conditional_edges("extraction_agent", _route_after_extraction)
    builder.add_edge("vendor_rag", "po_rag")
    builder.add_edge("po_rag", "validation_agent")
    builder.add_edge("validation_agent", "duplicate_agent")
    builder.add_conditional_edges("duplicate_agent", _route_after_duplicate)
    builder.add_edge("po_matcher", "approval_router")
    builder.add_conditional_edges("approval_router", _route_after_approval_router)
    builder.add_conditional_edges("human_review", _route_after_human_review)
    builder.add_edge("erp_writer", END)

    return builder.compile()


# ── Singleton Graph ───────────────────────────────────────────────────────────

_graph: Any = None


def get_invoice_graph(
    ocr_node_fn=None,
    extraction_agent_fn=None,
    vendor_rag_fn=None,
    po_rag_fn=None,
    validation_agent_fn=None,
    duplicate_agent_fn=None,
    po_matcher_fn=None,
    approval_router_fn=None,
    human_review_fn=None,
    erp_writer_fn=None,
) -> Any:
    """Return the compiled graph. Creates it on first call."""
    global _graph
    if _graph is None:
        _graph = build_invoice_graph(
            ocr_node_fn=ocr_node_fn,
            extraction_agent_fn=extraction_agent_fn,
            vendor_rag_fn=vendor_rag_fn,
            po_rag_fn=po_rag_fn,
            validation_agent_fn=validation_agent_fn,
            duplicate_agent_fn=duplicate_agent_fn,
            po_matcher_fn=po_matcher_fn,
            approval_router_fn=approval_router_fn,
            human_review_fn=human_review_fn,
            erp_writer_fn=erp_writer_fn,
        )
    return _graph
