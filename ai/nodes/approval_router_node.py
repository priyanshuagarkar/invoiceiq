"""
Approval Router Node — deterministic routing based on invoice validation state and amount.

Routing priority (highest to lowest):
  1. Validation failed         → EXCEPTION_QUEUE
  2. Duplicate detected        → REJECT
  3. Amount missing            → EXCEPTION_QUEUE
  4. Amount ≤ auto_threshold   → AUTO_APPROVE
  5. Amount ≤ mgr_threshold    → MANAGER_REVIEW
  6. Amount > mgr_threshold    → CFO_REVIEW
"""

from __future__ import annotations

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

# Decision constants — referenced by tests and the routing edge function
AUTO_APPROVE = "AUTO_APPROVE"
MANAGER_REVIEW = "MANAGER_REVIEW"
CFO_REVIEW = "CFO_REVIEW"
EXCEPTION_QUEUE = "EXCEPTION_QUEUE"
REJECT = "REJECT"


def approval_router_node(state: dict, *, invoice_repo=None) -> dict:
    invoice_id = state.get("invoice_id", "")
    tenant_id = state.get("tenant_id", "")
    extracted = state.get("extracted_invoice") or {}
    total_amount = extracted.get("total_amount")
    failed_rules = state.get("failed_rules") or []
    dup_result = state.get("duplicate_result") or {}

    decision, reason = _route(failed_rules, dup_result, total_amount)

    logger.info(
        "approval_router_decision",
        invoice_id=invoice_id,
        decision=decision,
        total_amount=total_amount,
        failed_rules=failed_rules,
    )

    if invoice_repo:
        _update_invoice_status(invoice_repo, tenant_id, invoice_id, decision, reason)

    return {
        "current_node": "approval_router",
        "approval_decision": decision,
        "routing_reason": reason,
    }


def _route(
    failed_rules: list[str],
    dup_result: dict,
    total_amount: float | None,
) -> tuple[str, str]:
    if failed_rules:
        return EXCEPTION_QUEUE, f"Validation failed: {', '.join(failed_rules)}"

    if dup_result.get("is_duplicate"):
        dup_id = dup_result.get("duplicate_invoice_id", "unknown")
        return REJECT, f"Duplicate of invoice {dup_id}"

    if total_amount is None:
        return EXCEPTION_QUEUE, "Total amount could not be extracted"

    auto_t = settings.approval_auto_threshold
    mgr_t = settings.approval_manager_threshold

    if total_amount <= auto_t:
        return AUTO_APPROVE, f"Amount {total_amount} ≤ auto-approve threshold {auto_t}"
    if total_amount <= mgr_t:
        return MANAGER_REVIEW, f"Amount {total_amount} requires manager review (>{auto_t}, ≤{mgr_t})"
    return CFO_REVIEW, f"Amount {total_amount} requires CFO approval (>{mgr_t})"


def _update_invoice_status(
    invoice_repo,
    tenant_id: str,
    invoice_id: str,
    decision: str,
    reason: str,
) -> None:
    status_map = {
        AUTO_APPROVE: InvoiceStatus.APPROVED,
        MANAGER_REVIEW: InvoiceStatus.PENDING_APPROVAL,
        CFO_REVIEW: InvoiceStatus.PENDING_APPROVAL,
        REJECT: InvoiceStatus.REJECTED,
        EXCEPTION_QUEUE: InvoiceStatus.FAILED,
    }
    target_status = status_map.get(decision)
    if target_status:
        try:
            invoice_repo.update_status(tenant_id, invoice_id, target_status)
        except Exception as exc:
            logger.warning(
                "approval_router_status_update_failed",
                invoice_id=invoice_id,
                decision=decision,
                error=str(exc),
            )
