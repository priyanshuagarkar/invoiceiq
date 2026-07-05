"""
Unit tests for app/services/report_service.py.

Test matrix:
  1. get_dashboard_kpis — returns correct KPI structure
  2. get_dashboard_kpis — auto_approve_rate = 0 when no approvals exist
  3. export_invoice_register — returns filtered list for a given status
  4. export_invoice_register — returns all invoices when no status filter
  5. get_accuracy_metrics — returns stub with correct structure
  6. get_dashboard_kpis — cost_savings calculated when processed > 0
"""

from __future__ import annotations

from unittest.mock import MagicMock

from app.schemas.invoice import InvoiceStatus
from app.services.report_service import ReportService


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_list_item(invoice_id: str, status: InvoiceStatus = InvoiceStatus.PROCESSED):
    item = MagicMock()
    item.invoice_id = invoice_id
    item.status = status
    item.vendor_name = "Acme Corp"
    item.invoice_number = f"INV-{invoice_id[-3:]}"
    item.invoice_date = "2024-01-15"
    item.total_amount = 1080.0
    item.currency = "USD"
    item.po_number = "PO-001"
    item.approval_decision = "AUTO_APPROVE"
    item.submitted_at = "2024-01-15T10:00:00Z"
    item.updated_at = "2024-01-15T11:00:00Z"
    item.original_filename = "invoice.pdf"
    return item


def _make_service(status_map: dict | None = None):
    """Build a ReportService with a mocked invoice_repo.

    status_map: {InvoiceStatus → [items]} — controls what list() returns per status.
    """
    repo = MagicMock()
    status_map = status_map or {}

    def _mock_list(tenant_id, status=None, limit=500, cursor=None):
        if status in status_map:
            items = status_map[status]
        else:
            items = []
        return items, None

    repo.list.side_effect = _mock_list
    return ReportService(repo), repo


# ── Test 1: get_dashboard_kpis returns correct structure ──────────────────────

def test_dashboard_kpis_returns_correct_structure():
    processed_items = [_make_list_item(f"inv-00{i}") for i in range(3)]
    service, _ = _make_service({InvoiceStatus.PROCESSED: processed_items})

    kpis = service.get_dashboard_kpis("tenant-abc")

    assert kpis.total_invoices >= 3
    assert kpis.processed_count == 3
    assert isinstance(kpis.auto_approve_rate_pct, float)
    assert isinstance(kpis.status_breakdown, list)
    assert len(kpis.status_breakdown) == len(InvoiceStatus)


# ── Test 2: auto_approve_rate = 0 when no approvals ──────────────────────────

def test_auto_approve_rate_zero_when_no_approvals():
    service, _ = _make_service()  # all statuses return []
    kpis = service.get_dashboard_kpis("tenant-abc")
    assert kpis.auto_approve_rate_pct == 0.0


# ── Test 3: export with status filter returns filtered rows ───────────────────

def test_export_with_status_filter():
    processed = [_make_list_item("inv-001"), _make_list_item("inv-002")]
    service, repo = _make_service({InvoiceStatus.PROCESSED: processed})

    rows = service.export_invoice_register("tenant-abc", status_filter=InvoiceStatus.PROCESSED)

    repo.list.assert_called_once_with("tenant-abc", status=InvoiceStatus.PROCESSED, limit=1000)
    assert len(rows) == 2
    assert rows[0].invoice_id in {"inv-001", "inv-002"}


# ── Test 4: export without filter iterates all statuses ───────────────────────

def test_export_without_filter_queries_all_statuses():
    service, repo = _make_service()
    rows = service.export_invoice_register("tenant-abc")
    # One call per InvoiceStatus member
    assert repo.list.call_count == len(InvoiceStatus)


# ── Test 5: get_accuracy_metrics returns stub structure ───────────────────────

def test_accuracy_metrics_returns_stub_structure():
    service, _ = _make_service()
    report = service.get_accuracy_metrics("tenant-abc")

    assert report.overall_accuracy_pct == 0.0
    assert report.sample_size == 0
    assert len(report.fields) > 0
    field_names = [f.field for f in report.fields]
    assert "vendor_name" in field_names
    assert "total_amount" in field_names


# ── Test 6: cost savings calculated when processed > 0 ───────────────────────

def test_cost_savings_set_when_processed_invoices_exist():
    processed = [_make_list_item("inv-001"), _make_list_item("inv-002")]
    service, _ = _make_service({InvoiceStatus.PROCESSED: processed})

    kpis = service.get_dashboard_kpis("tenant-abc")

    assert kpis.estimated_cost_savings_usd is not None
    # 2 invoices × ($35 - $0.05) = $69.90
    assert abs(kpis.estimated_cost_savings_usd - 69.90) < 0.01
