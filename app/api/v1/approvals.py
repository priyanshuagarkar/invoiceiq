"""
Approval API endpoints.

Routes:
  GET  /api/v1/approvals/queue            — pending approvals for a role
  POST /api/v1/approvals/{id}/action      — approve or reject
  POST /api/v1/approvals/{id}/escalate    — escalate to CFO or exception queue

Authentication is a stub (full Cognito JWT implemented in M5).
RBAC is enforced by ApprovalService via assigned_role comparison.
"""

from __future__ import annotations

from typing import Any

import boto3
from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.exceptions import (
    ApprovalNotFoundError,
    ConflictError,
    InsufficientApprovalPermissionError,
)
from app.core.logging import get_logger
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.approval import (
    ApprovalActionRequest,
    ApprovalEscalateRequest,
    ApprovalQueueResponse,
    ApprovalResponse,
)
from app.services.approval_service import ApprovalService

router = APIRouter(tags=["approvals"])
logger = get_logger(__name__)

_TEMP_TENANT_ID = "default"
_TEMP_USER_ID = "user-stub"
_TEMP_USER_ROLE = "MANAGER"


def _get_approval_service() -> ApprovalService:
    boto_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        boto_kwargs["endpoint_url"] = settings.aws_endpoint_url

    dynamodb = boto3.resource("dynamodb", **boto_kwargs)
    sqs = boto3.client("sqs", **boto_kwargs)

    approval_repo = ApprovalRepository(dynamodb, settings.dynamodb_approvals_table)
    invoice_repo = InvoiceRepository(dynamodb, settings.dynamodb_invoices_table)
    return ApprovalService(approval_repo, invoice_repo, sqs)


@router.get(
    "/approvals/queue",
    response_model=None,
    summary="Get pending approval queue for a role",
)
async def get_approval_queue(
    role: str = Query(default="MANAGER", description="MANAGER or CFO"),
    limit: int = Query(default=20, ge=1, le=50),
    service: ApprovalService = Depends(_get_approval_service),
) -> JSONResponse:
    try:
        items = service._approval_repo.get_pending_for_role(
            _TEMP_TENANT_ID, role, limit=limit
        )
        data = [
            ApprovalResponse(
                approval_id=a.approval_id,
                invoice_id=a.invoice_id,
                assigned_role=a.assigned_role,
                status=a.status,
                action_by=a.action_by,
                action_at=a.action_at,
                rejection_reason=a.rejection_reason,
                total_amount=a.total_amount,
                currency=a.currency,
                vendor_name=a.vendor_name,
                routing_reason=a.routing_reason,
                created_at=a.created_at,
                expires_at=a.expires_at,
            ).model_dump()
            for a in items
        ]
        return JSONResponse(
            content={
                "success": True,
                "data": {"items": data, "count": len(data), "next_cursor": None},
                "message": "",
                "error": None,
            }
        )
    except Exception as exc:
        logger.error("approvals_queue_error", error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"success": False, "data": None, "message": str(exc), "error": None},
        )


@router.post(
    "/approvals/{approval_id}/action",
    summary="Approve or reject an invoice",
)
async def approval_action(
    approval_id: str,
    body: ApprovalActionRequest,
    service: ApprovalService = Depends(_get_approval_service),
) -> JSONResponse:
    try:
        if body.action == "approved":
            service.approve(
                _TEMP_TENANT_ID,
                approval_id,
                _TEMP_USER_ID,
                user_role=_TEMP_USER_ROLE,
                notes=body.notes,
            )
        else:
            service.reject(
                _TEMP_TENANT_ID,
                approval_id,
                _TEMP_USER_ID,
                rejection_reason=body.rejection_reason or "Rejected by reviewer",
                user_role=_TEMP_USER_ROLE,
                notes=body.notes,
            )
        return JSONResponse(
            content={"success": True, "data": {"approval_id": approval_id, "action": body.action}, "message": "", "error": None}
        )
    except (ApprovalNotFoundError, ConflictError, InsufficientApprovalPermissionError) as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"success": False, "data": None, "message": exc.message, "error": {"code": exc.error_code, "details": []}},
        )
    except Exception as exc:
        logger.error("approval_action_error", approval_id=approval_id, error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"success": False, "data": None, "message": "Internal error", "error": None},
        )


@router.post(
    "/approvals/{approval_id}/escalate",
    summary="Escalate an approval to CFO or exception queue",
)
async def escalate_approval(
    approval_id: str,
    body: ApprovalEscalateRequest,
    service: ApprovalService = Depends(_get_approval_service),
) -> JSONResponse:
    try:
        service.escalate(
            _TEMP_TENANT_ID,
            approval_id,
            _TEMP_USER_ID,
            escalate_to=body.escalate_to,
            reason=body.reason,
            user_role=_TEMP_USER_ROLE,
        )
        return JSONResponse(
            content={
                "success": True,
                "data": {"approval_id": approval_id, "escalated_to": body.escalate_to},
                "message": "",
                "error": None,
            }
        )
    except (ApprovalNotFoundError, ConflictError, InsufficientApprovalPermissionError) as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"success": False, "data": None, "message": exc.message, "error": {"code": exc.error_code, "details": []}},
        )
    except Exception as exc:
        logger.error("approval_escalate_error", approval_id=approval_id, error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"success": False, "data": None, "message": "Internal error", "error": None},
        )
