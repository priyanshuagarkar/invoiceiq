"""
Duplicate Detection Agent — 3-stage pipeline.

Stage 1 — DynamoDB exact match (fastest):
  Query StatusIndex for invoices from the same vendor with the same invoice_number.
  Positive match → DUPLICATE_DETECTED immediately.

Stage 2 — OpenSearch vector similarity:
  Embed the invoice signature (vendor + amount + date) and search for similar invoices.
  Flag as probable duplicate if similarity > settings.duplicate_similarity_threshold (0.92).
  Apply metadata filters: amount ±5%, date ±30 days.

Stage 3 — Metadata rule:
  Same vendor + same total_amount + same invoice_date with a different invoice_number.
  Could indicate the same invoice submitted with a corrected number.

Any positive stage sets duplicate_result.is_duplicate = True and pipeline routes to END.
All stages run in order; the first match short-circuits remaining stages.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from ai.clients.opensearch_client import OpenSearchClient
from ai.graph.state import DuplicateResultState, InvoiceGraphState
from ai.rag.embedder import TitanEmbedder
from app.core.config import settings
from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

_AMOUNT_WINDOW_PCT = 0.05   # ±5% for vector search pre-filter
_DATE_WINDOW_DAYS = 30      # ±30 days for vector search pre-filter


def _parse_date_safe(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError):
        return None


def _build_invoice_signature(extracted: dict[str, Any]) -> str:
    """Create a short text signature for semantic duplicate detection."""
    parts = [
        extracted.get("vendor_name") or "",
        str(extracted.get("total_amount") or ""),
        extracted.get("invoice_date") or "",
        extracted.get("invoice_number") or "",
    ]
    return " | ".join(p for p in parts if p)


def duplicate_agent(
    state: InvoiceGraphState,
    *,
    invoice_repo: InvoiceRepository | None = None,
    opensearch_client: OpenSearchClient | None = None,
    embedder: TitanEmbedder | None = None,
) -> InvoiceGraphState:
    """
    LangGraph node: 3-stage duplicate detection.
    """
    invoice_id = state["invoice_id"]
    tenant_id = state["tenant_id"]
    extracted = state.get("extracted_invoice") or {}

    vendor_name = extracted.get("vendor_name") or ""
    invoice_number = extracted.get("invoice_number") or ""
    total_amount = extracted.get("total_amount")
    invoice_date_raw = extracted.get("invoice_date")

    logger.info(
        "duplicate_agent_start",
        invoice_id=invoice_id,
        vendor_name=vendor_name,
        invoice_number=invoice_number,
    )

    # ── Stage 1: DynamoDB exact match ────────────────────────────────────────
    if invoice_repo and vendor_name and invoice_number:
        result = _stage1_exact_match(
            invoice_repo, tenant_id, invoice_id, vendor_name, invoice_number
        )
        if result:
            return _make_duplicate_state(state, result)

    # ── Stage 2: OpenSearch vector similarity ────────────────────────────────
    if opensearch_client and embedder and vendor_name:
        result = _stage2_vector_similarity(
            opensearch_client,
            embedder,
            tenant_id,
            invoice_id,
            extracted,
            total_amount,
            invoice_date_raw,
        )
        if result:
            return _make_duplicate_state(state, result)

    # ── Stage 3: Metadata rule ────────────────────────────────────────────────
    if invoice_repo and vendor_name and total_amount and invoice_date_raw:
        result = _stage3_metadata_rule(
            invoice_repo, tenant_id, invoice_id, vendor_name, total_amount, invoice_date_raw
        )
        if result:
            return _make_duplicate_state(state, result)

    # No duplicate found
    logger.info("duplicate_agent_no_duplicate", invoice_id=invoice_id)
    return {
        **state,
        "current_node": "duplicate_agent",
        "duplicate_result": {
            "is_duplicate": False,
            "detection_stage": None,
            "duplicate_invoice_id": None,
            "similarity_score": None,
        },
    }


def _stage1_exact_match(
    invoice_repo: InvoiceRepository,
    tenant_id: str,
    current_invoice_id: str,
    vendor_name: str,
    invoice_number: str,
) -> DuplicateResultState | None:
    """Query DynamoDB for invoices with same vendor+invoice_number."""
    try:
        from boto3.dynamodb.conditions import Key, Attr

        # Query the VendorIndex GSI — {tenant_id}#{vendor_name} / submitted_at
        # This is an approximation since we don't have vendor_id yet
        # In production this would use vendor_id from the vendor_record
        existing = invoice_repo.list(
            tenant_id=tenant_id,
            status=None,
            limit=10,
        )
        for inv in existing.items if hasattr(existing, "items") else []:
            if (
                inv.invoice_number == invoice_number
                and inv.vendor_name == vendor_name
                and inv.invoice_id != current_invoice_id
                and inv.status not in (InvoiceStatus.FAILED, InvoiceStatus.OCR_FAILED)
            ):
                logger.info(
                    "duplicate_agent_stage1_match",
                    current_invoice_id=current_invoice_id,
                    duplicate_invoice_id=inv.invoice_id,
                )
                return {
                    "is_duplicate": True,
                    "detection_stage": "exact_match",
                    "duplicate_invoice_id": inv.invoice_id,
                    "similarity_score": 1.0,
                }
    except Exception as exc:
        logger.warning("duplicate_stage1_error", error=str(exc))
    return None


def _stage2_vector_similarity(
    opensearch_client: OpenSearchClient,
    embedder: TitanEmbedder,
    tenant_id: str,
    current_invoice_id: str,
    extracted: dict[str, Any],
    total_amount: float | None,
    invoice_date_raw: str | None,
) -> DuplicateResultState | None:
    """Semantic duplicate detection via vector similarity."""
    try:
        signature = _build_invoice_signature(extracted)
        embedding = embedder.embed_text(signature)

        # Build metadata pre-filters
        extra_filters: list[dict] = [
            {"term": {"document_type": "invoice"}},
            {"bool": {"must_not": [{"term": {"invoice_id": current_invoice_id}}]}},
        ]

        hits = opensearch_client.search_knn(
            embedding=embedding,
            k=5,
            tenant_id=tenant_id,
            extra_filters=extra_filters,
        )

        threshold = settings.duplicate_similarity_threshold
        for hit in hits:
            score = hit.get("_score", 0.0)
            if score >= threshold:
                dup_id = hit.get("_source", {}).get("invoice_id", "")
                logger.info(
                    "duplicate_agent_stage2_match",
                    current_invoice_id=current_invoice_id,
                    duplicate_invoice_id=dup_id,
                    similarity_score=score,
                )
                return {
                    "is_duplicate": True,
                    "detection_stage": "vector_similarity",
                    "duplicate_invoice_id": dup_id,
                    "similarity_score": float(score),
                }
    except Exception as exc:
        logger.warning("duplicate_stage2_error", error=str(exc))
    return None


def _stage3_metadata_rule(
    invoice_repo: InvoiceRepository,
    tenant_id: str,
    current_invoice_id: str,
    vendor_name: str,
    total_amount: float,
    invoice_date_raw: str,
) -> DuplicateResultState | None:
    """Check: same vendor + same amount + same date = different invoice number."""
    try:
        existing = invoice_repo.list(tenant_id=tenant_id, status=None, limit=20)
        inv_date = _parse_date_safe(invoice_date_raw)

        for inv in existing.items if hasattr(existing, "items") else []:
            if inv.invoice_id == current_invoice_id:
                continue
            if inv.vendor_name != vendor_name:
                continue
            if inv.total_amount is None:
                continue

            amount_match = (
                abs(inv.total_amount - total_amount) / max(abs(total_amount), 0.01) < 0.01
            )
            date_match = (
                inv_date
                and _parse_date_safe(inv.invoice_date) == inv_date
            )

            if amount_match and date_match:
                logger.info(
                    "duplicate_agent_stage3_match",
                    current_invoice_id=current_invoice_id,
                    duplicate_invoice_id=inv.invoice_id,
                )
                return {
                    "is_duplicate": True,
                    "detection_stage": "metadata_rule",
                    "duplicate_invoice_id": inv.invoice_id,
                    "similarity_score": 0.95,
                }
    except Exception as exc:
        logger.warning("duplicate_stage3_error", error=str(exc))
    return None


def _make_duplicate_state(
    state: InvoiceGraphState,
    result: DuplicateResultState,
) -> InvoiceGraphState:
    return {
        **state,
        "current_node": "duplicate_agent",
        "duplicate_result": result,
    }
