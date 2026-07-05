"""
Unit tests for app/services/approval_service.py.

Test matrix:
  1. approve() — success: DynamoDB updated, SQS callback sent
  2. reject() — success: rejection_reason stored, SQS callback sent
  3. approve() on non-PENDING approval → ConflictError
  4. approve() with wrong role → InsufficientApprovalPermissionError
  5. escalate() — success: status=ESCALATED
  6. approve() when SQS fails → error logged but no exception raised
"""

from __future__ import annotations

from unittest.mock import MagicMock, call, patch

import pytest

from app.core.exceptions import ConflictError, InsufficientApprovalPermissionError
from app.schemas.approval import ApprovalRecord
from app.services.approval_service import ApprovalService


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_approval(status="PENDING", assigned_role="MANAGER"):
    return ApprovalRecord(
        approval_id="appr-001",
        tenant_id="tenant-abc",
        invoice_id="inv-001",
        assigned_role=assigned_role,
        status=status,
        created_at="2024-01-15T10:00:00Z",
        updated_at="2024-01-15T10:00:00Z",
    )


def _make_service(approval: ApprovalRecord | None = None):
    approval_repo = MagicMock()
    approval_repo.get_by_id.return_value = approval or _make_approval()
    invoice_repo = MagicMock()
    sqs = MagicMock()
    return ApprovalService(approval_repo, invoice_repo, sqs), approval_repo, invoice_repo, sqs


# ── Test 1: approve() success ────────────────────────────────────────────────

def test_approve_updates_dynamo_and_sends_sqs():
    service, approval_repo, invoice_repo, sqs = _make_service()

    with patch("app.services.approval_service.settings") as mock_settings:
        mock_settings.sqs_invoice_processing_queue_url = "http://sqs/queue"
        service.approve("tenant-abc", "appr-001", "user-123", user_role="MANAGER")

    approval_repo.update_action.assert_called_once_with(
        "tenant-abc", "appr-001", "APPROVED", "user-123", notes=None
    )
    sqs.send_message.assert_called_once()
    msg = sqs.send_message.call_args[1]["MessageBody"]
    import json
    parsed = json.loads(msg)
    assert parsed["action"] == "approved"
    assert parsed["invoice_id"] == "inv-001"
    assert parsed["action_by"] == "user-123"


# ── Test 2: reject() success ─────────────────────────────────────────────────

def test_reject_stores_reason_in_dynamo_and_sends_sqs():
    service, approval_repo, invoice_repo, sqs = _make_service()

    with patch("app.services.approval_service.settings") as mock_settings:
        mock_settings.sqs_invoice_processing_queue_url = "http://sqs/queue"
        service.reject(
            "tenant-abc",
            "appr-001",
            "user-123",
            rejection_reason="Over budget",
            user_role="MANAGER",
        )

    approval_repo.update_action.assert_called_once_with(
        "tenant-abc",
        "appr-001",
        "REJECTED",
        "user-123",
        rejection_reason="Over budget",
        notes=None,
    )
    import json
    msg = json.loads(sqs.send_message.call_args[1]["MessageBody"])
    assert msg["action"] == "rejected"
    assert msg["rejection_reason"] == "Over budget"


# ── Test 3: approve() on non-PENDING → ConflictError ─────────────────────────

def test_approve_non_pending_raises_conflict():
    service, *_ = _make_service(approval=_make_approval(status="APPROVED"))
    with pytest.raises(ConflictError):
        service.approve("tenant-abc", "appr-001", "user-123")


# ── Test 4: wrong role → InsufficientApprovalPermissionError ─────────────────

def test_approve_wrong_role_raises_permission_error():
    # CFO approval being actioned by MANAGER role — not permitted
    service, *_ = _make_service(approval=_make_approval(assigned_role="CFO"))
    with pytest.raises(InsufficientApprovalPermissionError):
        service.approve("tenant-abc", "appr-001", "user-123", user_role="MANAGER")


# ── Test 5: escalate() success ───────────────────────────────────────────────

def test_escalate_updates_dynamo():
    service, approval_repo, *_ = _make_service()
    service.escalate(
        "tenant-abc",
        "appr-001",
        "user-123",
        escalate_to="CFO",
        reason="Requires executive sign-off",
        user_role="MANAGER",
    )
    approval_repo.update_action.assert_called_once()
    call_args = approval_repo.update_action.call_args
    assert call_args[0][2] == "ESCALATED"


# ── Test 6: SQS failure → logged but not re-raised ───────────────────────────

def test_sqs_failure_does_not_raise():
    service, approval_repo, invoice_repo, sqs = _make_service()
    sqs.send_message.side_effect = Exception("SQS down")

    with patch("app.services.approval_service.settings") as mock_settings:
        mock_settings.sqs_invoice_processing_queue_url = "http://sqs/queue"
        # Should not raise even when SQS is down
        service.approve("tenant-abc", "appr-001", "user-123", user_role="MANAGER")

    # DynamoDB was still updated
    approval_repo.update_action.assert_called_once()


# ── Test 7: approval not found → ApprovalNotFoundError ───────────────────────

def test_approve_not_found_raises():
    approval_repo = MagicMock()
    approval_repo.get_by_id.return_value = None
    service = ApprovalService(approval_repo, MagicMock(), MagicMock())

    from app.core.exceptions import ApprovalNotFoundError
    with pytest.raises(ApprovalNotFoundError):
        service.approve("tenant-abc", "missing-id", "user-123")
