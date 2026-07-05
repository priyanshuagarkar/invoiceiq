"""
Report service — aggregation, export, and accuracy metrics.

Data sources:
  - DynamoDB invoice table (status counts, field values)
  - Bedrock-extracted fields (stored on invoice records)

Production note: for high-volume tenants, replace DynamoDB queries with
CloudWatch custom metrics or an analytics store. The current implementation
queries up to 500 records per status bucket for local aggregation.
"""

from __future__ import annotations

from app.core.logging import get_logger
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceStatus
from app.schemas.shared import (
    AccuracyReport,
    DashboardKPIs,
    FieldAccuracyMetric,
    InvoiceExportRow,
    StatusCount,
)

logger = get_logger(__name__)

_QUERY_LIMIT = 500
_COST_PER_MANUAL_INVOICE = 35.0   # industry benchmark (USD)
_COST_PER_AI_INVOICE = 0.05       # estimated InvoiceIQ cost (USD)


class ReportService:
    def __init__(self, invoice_repo: InvoiceRepository) -> None:
        self._invoice_repo = invoice_repo

    def get_dashboard_kpis(self, tenant_id: str) -> DashboardKPIs:
        """Aggregate counts per status and derive KPI metrics."""
        status_counts: dict[str, int] = {}

        for status in InvoiceStatus:
            try:
                items, _ = self._invoice_repo.list(
                    tenant_id, status=status, limit=_QUERY_LIMIT
                )
                status_counts[status.value] = len(items)
            except Exception as exc:
                logger.warning(
                    "report_status_query_failed",
                    tenant_id=tenant_id,
                    status=status.value,
                    error=str(exc),
                )
                status_counts[status.value] = 0

        total = sum(status_counts.values())
        processed = status_counts.get(InvoiceStatus.PROCESSED.value, 0)
        pending = status_counts.get(InvoiceStatus.PENDING_APPROVAL.value, 0)
        auto_approved = status_counts.get(InvoiceStatus.APPROVED.value, 0)
        failed = status_counts.get(InvoiceStatus.FAILED.value, 0)

        # Auto-approve rate = auto-approved / (auto-approved + human-reviewed)
        human_reviewed = pending + status_counts.get(InvoiceStatus.REJECTED.value, 0)
        denominator = auto_approved + human_reviewed
        auto_rate = (auto_approved / denominator * 100.0) if denominator > 0 else 0.0

        # Cost savings estimate
        savings: float | None = None
        if processed > 0:
            savings = round(
                processed * (_COST_PER_MANUAL_INVOICE - _COST_PER_AI_INVOICE), 2
            )

        breakdown = [
            StatusCount(status=s, count=c)
            for s, c in sorted(status_counts.items())
        ]

        return DashboardKPIs(
            total_invoices=total,
            pending_approval=pending,
            processed_count=processed,
            failed_count=failed,
            auto_approve_rate_pct=round(auto_rate, 1),
            status_breakdown=breakdown,
            estimated_cost_savings_usd=savings,
        )

    def export_invoice_register(
        self,
        tenant_id: str,
        status_filter: InvoiceStatus | None = None,
        limit: int = 1000,
    ) -> list[InvoiceExportRow]:
        """Return invoice data suitable for CSV/JSON export."""
        rows: list[InvoiceExportRow] = []

        if status_filter is not None:
            items, _ = self._invoice_repo.list(
                tenant_id, status=status_filter, limit=limit
            )
            for item in items:
                rows.append(_to_export_row(item))
        else:
            # Export across all statuses
            for status in InvoiceStatus:
                try:
                    items, _ = self._invoice_repo.list(
                        tenant_id, status=status, limit=limit // len(InvoiceStatus) + 1
                    )
                    for item in items:
                        rows.append(_to_export_row(item))
                except Exception as exc:
                    logger.warning(
                        "report_export_status_failed",
                        tenant_id=tenant_id,
                        status=status.value,
                        error=str(exc),
                    )

        # Sort by submitted_at descending
        rows.sort(key=lambda r: r.submitted_at, reverse=True)
        return rows[:limit]

    def get_accuracy_metrics(self, tenant_id: str) -> AccuracyReport:
        """
        Return extraction accuracy metrics.

        Full evaluation requires the ground-truth dataset built in M8.
        Until then, this returns the schema with zeroed metrics so the
        frontend can render the dashboard structure.
        """
        fields = [
            FieldAccuracyMetric(
                field=f,
                accuracy_pct=0.0,
                sample_size=0,
                note="Requires evaluation dataset (M8)",
            )
            for f in [
                "vendor_name",
                "invoice_number",
                "invoice_date",
                "total_amount",
                "currency",
                "po_number",
                "due_date",
            ]
        ]
        return AccuracyReport(
            overall_accuracy_pct=0.0,
            sample_size=0,
            fields=fields,
            note="Evaluation dataset will be wired in Milestone 8.",
        )


def _to_export_row(item) -> InvoiceExportRow:
    return InvoiceExportRow(
        invoice_id=item.invoice_id,
        status=item.status.value if hasattr(item.status, "value") else str(item.status),
        vendor_name=getattr(item, "vendor_name", None),
        invoice_number=getattr(item, "invoice_number", None),
        invoice_date=getattr(item, "invoice_date", None),
        total_amount=getattr(item, "total_amount", None),
        currency=getattr(item, "currency", None),
        po_number=getattr(item, "po_number", None),
        approval_decision=getattr(item, "approval_decision", None),
        submitted_at=getattr(item, "submitted_at", ""),
        updated_at=getattr(item, "updated_at", ""),
        original_filename=getattr(item, "original_filename", ""),
    )
