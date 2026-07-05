"""Approval Pydantic schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ApprovalRecord(BaseModel):
    """Maps to a single DynamoDB item in the approvals table."""

    approval_id: str
    tenant_id: str
    invoice_id: str
    assigned_role: str          # "MANAGER" | "CFO"
    assigned_user_id: str | None = None
    status: str = "PENDING"    # PENDING | APPROVED | REJECTED | ESCALATED | EXPIRED
    action_by: str | None = None
    action_at: str | None = None
    rejection_reason: str | None = None
    notes: str | None = None
    # Step Functions task token — populated when the state machine sends the callback
    task_token: str | None = None
    step_fn_execution_arn: str | None = None
    # Routing context
    routing_reason: str | None = None
    total_amount: float | None = None
    currency: str | None = None
    vendor_name: str | None = None
    created_at: str
    updated_at: str
    # 72-hour SLA deadline
    expires_at: str | None = None


class ApprovalActionRequest(BaseModel):
    action: str = Field(..., pattern="^(approved|rejected)$")
    rejection_reason: str | None = None
    notes: str | None = None


class ApprovalEscalateRequest(BaseModel):
    escalate_to: str = Field(..., pattern="^(CFO|EXCEPTION_QUEUE)$")
    reason: str


class ApprovalResponse(BaseModel):
    approval_id: str
    invoice_id: str
    assigned_role: str
    status: str
    action_by: str | None = None
    action_at: str | None = None
    rejection_reason: str | None = None
    total_amount: float | None = None
    currency: str | None = None
    vendor_name: str | None = None
    routing_reason: str | None = None
    created_at: str
    expires_at: str | None = None


class ApprovalQueueResponse(BaseModel):
    items: list[ApprovalResponse]
    count: int
    next_cursor: str | None = None


# SQS message sent by the approval service to resume the LangGraph pipeline
class ApprovalCallbackMessage(BaseModel):
    message_type: str = "approval_callback"
    invoice_id: str
    tenant_id: str
    approval_id: str
    action: str            # "approved" | "rejected"
    action_by: str
    action_at: str
    rejection_reason: str | None = None
    correlation_id: str
