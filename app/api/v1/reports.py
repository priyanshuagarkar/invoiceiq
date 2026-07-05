"""
Report API endpoints.

Routes:
  GET /api/v1/reports/dashboard   — KPI dashboard data
  GET /api/v1/reports/export      — invoice register export (JSON or CSV)
  GET /api/v1/reports/accuracy    — AI extraction accuracy metrics

All endpoints require authentication. The /export endpoint requires the
MANAGER or CFO role (AP team members cannot export the full register).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from app.core.dependencies import CurrentUserDep, get_dynamodb_resource
from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["reports"])
logger = get_logger(__name__)


def _get_report_service(
    db=Depends(get_dynamodb_resource),
) -> ReportService:
    from app.core.config import settings
    invoice_repo = InvoiceRepository(db, settings.dynamodb_invoices_table)
    return ReportService(invoice_repo)


ReportServiceDep = Annotated[ReportService, Depends(_get_report_service)]


@router.get(
    "/dashboard",
    summary="Get KPI dashboard data",
)
def get_dashboard(
    current_user: CurrentUserDep,
    service: ReportServiceDep,
) -> JSONResponse:
    kpis = service.get_dashboard_kpis(current_user.tenant_id)
    return JSONResponse(
        content={
            "success": True,
            "data": kpis.model_dump(),
            "message": "",
            "error": None,
        }
    )


@router.get(
    "/export",
    summary="Export invoice register",
    description="Returns all invoices as JSON. AP team cannot access this endpoint (requires MANAGER+ role).",
)
def export_invoices(
    current_user: CurrentUserDep,
    service: ReportServiceDep,
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    format: str = Query(default="json", pattern="^(json|csv)$"),
    limit: int = Query(default=500, ge=1, le=5000),
) -> Response:
    # RBAC: require MANAGER or CFO role
    if not current_user.has_role("manager", "cfo", "admin", "MANAGER", "CFO", "ADMIN"):
        return JSONResponse(
            status_code=403,
            content={
                "success": False,
                "data": None,
                "message": "Export requires MANAGER or CFO role",
                "error": {"code": "ACCESS_DENIED", "details": []},
            },
        )

    rows = service.export_invoice_register(
        current_user.tenant_id,
        status_filter=status_filter,
        limit=limit,
    )

    if format == "csv":
        import csv, io
        output = io.StringIO()
        if rows:
            writer = csv.DictWriter(output, fieldnames=list(rows[0].model_fields.keys()))
            writer.writeheader()
            for row in rows:
                writer.writerow(row.model_dump())
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=invoice-register.csv"},
        )

    return JSONResponse(
        content={
            "success": True,
            "data": {
                "items": [r.model_dump() for r in rows],
                "count": len(rows),
            },
            "message": "",
            "error": None,
        }
    )


@router.get(
    "/accuracy",
    summary="Get AI extraction accuracy metrics",
)
def get_accuracy_metrics(
    current_user: CurrentUserDep,
    service: ReportServiceDep,
) -> JSONResponse:
    report = service.get_accuracy_metrics(current_user.tenant_id)
    return JSONResponse(
        content={
            "success": True,
            "data": report.model_dump(),
            "message": "",
            "error": None,
        }
    )
