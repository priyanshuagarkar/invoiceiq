"""
Approval Service — business logic for approve, reject, and escalate actions.

Flow after an action:
  1. Validate approval exists and is in PENDING state.
  2. Validate caller has permission (assigned_role or admin).
  3. Update ApprovalRecord in DynamoDB.
  4. Send SQS approval_callback message to resume the LangGraph pipeline.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.core.exceptions import (
    ApprovalNotFoundError,
    ConflictError,
    InsufficientApprovalPermissionError,
)
from app.core.logging import get_logger
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

# Roles that can approve invoices without being specifically assigned
_ROLE_HIERARCHY: dict[str, set[str]] = {
    "MANAGER": {"MANAGER", "CFO", "ADMIN"},
    "CFO": {"CFO", "ADMIN"},
    "ADMIN": {"ADMIN"},
}


class ApprovalService:
    def __init__(
        self,
        approval_repo,
        invoice_repo,
        sqs_client,
    ) -> None:
        self._approval_repo = approval_repo
        self._invoice_repo = invoice_repo
        self._sqs = sqs_client

    def approve(
        self,
        tenant_id: str,
        approval_id: str,
        user_id: str,
        user_role: str = "MANAGER",
        notes: str | None = None,
    ) -> None:
        approval = self._get_pending_or_raise(tenant_id, approval_id)
        self._check_permission(approval, user_role)

        self._approval_repo.update_action(
            tenant_id,
            approval_id,
            "APPROVED",
            user_id,
            notes=notes,
        )

        now = datetime.now(timezone.utc).isoformat()
        self._send_callback(
            tenant_id=tenant_id,
            invoice_id=approval.invoice_id,
            approval_id=approval_id,
            action="approved",
            action_by=user_id,
            action_at=now,
        )
        logger.info(
            "approval_service_approved",
            approval_id=approval_id,
            user_id=user_id,
        )

    def reject(
        self,
        tenant_id: str,
        approval_id: str,
        user_id: str,
        rejection_reason: str,
        user_role: str = "MANAGER",
        notes: str | None = None,
    ) -> None:
        approval = self._get_pending_or_raise(tenant_id, approval_id)
        self._check_permission(approval, user_role)

        self._approval_repo.update_action(
            tenant_id,
            approval_id,
            "REJECTED",
            user_id,
            rejection_reason=rejection_reason,
            notes=notes,
        )

        now = datetime.now(timezone.utc).isoformat()
        self._send_callback(
            tenant_id=tenant_id,
            invoice_id=approval.invoice_id,
            approval_id=approval_id,
            action="rejected",
            action_by=user_id,
            action_at=now,
            rejection_reason=rejection_reason,
        )
        logger.info(
            "approval_service_rejected",
            approval_id=approval_id,
            user_id=user_id,
            rejection_reason=rejection_reason,
        )

    def escalate(
        self,
        tenant_id: str,
        approval_id: str,
        user_id: str,
        escalate_to: str,
        reason: str,
        user_role: str = "MANAGER",
    ) -> None:
        approval = self._get_pending_or_raise(tenant_id, approval_id)
        self._check_permission(approval, user_role)

        # Update assigned_role — escalation changes who is responsible
        now = datetime.now(timezone.utc).isoformat()
        self._approval_repo.update_action(
            tenant_id,
            approval_id,
            "ESCALATED",
            user_id,
            notes=f"Escalated to {escalate_to}: {reason}",
        )
        logger.info(
            "approval_service_escalated",
            approval_id=approval_id,
            escalate_to=escalate_to,
            reason=reason,
        )

    # ── Private ────────────────────────────────────────────────────────────────

    def _get_pending_or_raise(self, tenant_id: str, approval_id: str):
        approval = self._approval_repo.get_by_id(tenant_id, approval_id)
        if approval is None:
            raise ApprovalNotFoundError(f"Approval {approval_id} not found")
        if approval.status != "PENDING":
            raise ConflictError(
                f"Approval {approval_id} is {approval.status}, not PENDING"
            )
        return approval

    def _check_permission(self, approval, user_role: str) -> None:
        permitted_roles = _ROLE_HIERARCHY.get(approval.assigned_role, set())
        if user_role not in permitted_roles:
            raise InsufficientApprovalPermissionError(
                f"Role '{user_role}' cannot action a '{approval.assigned_role}' approval"
            )

    def _send_callback(
        self,
        *,
        tenant_id: str,
        invoice_id: str,
        approval_id: str,
        action: str,
        action_by: str,
        action_at: str,
        rejection_reason: str | None = None,
    ) -> None:
        message: dict[str, Any] = {
            "message_type": "approval_callback",
            "invoice_id": invoice_id,
            "tenant_id": tenant_id,
            "approval_id": approval_id,
            "action": action,
            "action_by": action_by,
            "action_at": action_at,
            "correlation_id": str(uuid.uuid4()),
        }
        if rejection_reason:
            message["rejection_reason"] = rejection_reason

        try:
            self._sqs.send_message(
                QueueUrl=settings.sqs_invoice_processing_queue_url,
                MessageBody=json.dumps(message),
            )
            logger.info(
                "approval_callback_queued",
                approval_id=approval_id,
                action=action,
            )
        except Exception as exc:
            logger.error(
                "approval_callback_send_failed",
                approval_id=approval_id,
                error=str(exc),
            )
