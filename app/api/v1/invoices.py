"""
Invoice API routes — thin layer that delegates to InvoiceService.

No business logic here. Routers only:
  - Parse and validate HTTP request inputs
  - Call the appropriate service method
  - Return a standardised response envelope
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.dependencies import (
    CurrentUserDep,
    DynamoDBDep,
    S3ClientDep,
    SQSClientDep,
    SettingsDep,
    get_dynamodb_resource,
    get_s3_client,
    get_sqs_client,
)
from app.core.logging import get_logger
from app.repositories.document_repository import DocumentRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus

router = APIRouter(prefix="/invoices", tags=["invoices"])
logger = get_logger(__name__)


# ── Dependency Factory ────────────────────────────────────────────────────────


def get_invoice_service(
    db: DynamoDBDep,
    s3: S3ClientDep,
    sqs: SQSClientDep,
    cfg: SettingsDep,
):
    """Build InvoiceService with all injected dependencies."""
    from app.repositories.document_repository import DocumentRepository
    from app.repositories.invoice_repository import InvoiceRepository
    from app.services.invoice_service import InvoiceService

    return InvoiceService(
        invoice_repo=InvoiceRepository(db, cfg.dynamodb_invoices_table),
        document_repo=DocumentRepository(
            s3,
            cfg.s3_invoices_raw_bucket,
            cfg.s3_invoices_processed_bucket,
        ),
        sqs_client=sqs,
        queue_url=cfg.sqs_invoice_processing_queue_url,
    )


InvoiceServiceDep = Annotated[object, Depends(get_invoice_service)]


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post(
    "/upload",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload invoice for processing",
    description=(
        "Accepts a PDF or image file, stores it in S3, creates an invoice record, "
        "and enqueues it for AI processing. Returns 202 immediately — "
        "poll GET /invoices/{invoice_id} for status updates."
    ),
)
async def upload_invoice(
    file: UploadFile,
    current_user: CurrentUserDep,
    service: InvoiceServiceDep,
):
    from app.core.logging import _correlation_id_var

    content = await file.read()
    content_type = file.content_type or "application/octet-stream"

    result = await service.submit_invoice(
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        filename=file.filename or "invoice",
        content=content,
        content_type=content_type,
        correlation_id=_correlation_id_var.get(""),
    )

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "success": True,
            "data": result.model_dump(),
            "message": result.message,
            "error": None,
        },
    )


@router.get(
    "/{invoice_id}",
    summary="Get invoice detail",
    description="Returns the full extraction result, validation status, and approval history.",
)
def get_invoice(
    invoice_id: str,
    current_user: CurrentUserDep,
    service: InvoiceServiceDep,
):
    result = service.get_invoice(
        tenant_id=current_user.tenant_id,
        invoice_id=invoice_id,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "data": result.model_dump(),
            "message": "",
            "error": None,
        },
    )


@router.get(
    "",
    summary="List invoices",
    description="Returns a paginated list of invoices for the tenant. Filter by status.",
)
def list_invoices(
    current_user: CurrentUserDep,
    service: InvoiceServiceDep,
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    cursor: str | None = Query(default=None),
):
    result = service.list_invoices(
        tenant_id=current_user.tenant_id,
        status=status_filter,
        limit=limit,
        cursor=cursor,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "success": True,
            "data": result.model_dump(),
            "message": "",
            "error": None,
        },
    )


@router.delete(
    "/{invoice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete an invoice",
    description=(
        "Marks the invoice as deleted. Cannot delete PROCESSED or APPROVED invoices "
        "(409 Conflict) — those are financial records retained for audit."
    ),
)
def delete_invoice(
    invoice_id: str,
    current_user: CurrentUserDep,
    service: InvoiceServiceDep,
):
    from app.core.exceptions import ConflictError, InvoiceNotFoundError

    try:
        service.delete_invoice(
            tenant_id=current_user.tenant_id,
            invoice_id=invoice_id,
        )
        return JSONResponse(status_code=status.HTTP_204_NO_CONTENT, content=None)
    except InvoiceNotFoundError as exc:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"success": False, "data": None, "message": exc.message, "error": {"code": exc.error_code, "details": []}},
        )
    except ConflictError as exc:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"success": False, "data": None, "message": exc.message, "error": {"code": exc.error_code, "details": []}},
        )
