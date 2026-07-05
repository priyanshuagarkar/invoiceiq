"""Shared response envelope schemas used across all API endpoints."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ErrorDetail(BaseModel):
    code: str
    details: list[str] = []


class ResponseEnvelope(BaseModel, Generic[T]):
    success: bool
    data: T | None = None
    message: str = ""
    error: ErrorDetail | None = None


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    count: int
    next_cursor: str | None = None


# ── Report-specific schemas ────────────────────────────────────────────────────


class StatusCount(BaseModel):
    status: str
    count: int


class DashboardKPIs(BaseModel):
    total_invoices: int
    pending_approval: int
    processed_count: int
    failed_count: int
    auto_approve_rate_pct: float        # % of invoices auto-approved (no human review)
    status_breakdown: list[StatusCount]
    # Populated only when processing data is available
    avg_processing_time_seconds: float | None = None
    estimated_cost_savings_usd: float | None = None


class InvoiceExportRow(BaseModel):
    invoice_id: str
    status: str
    vendor_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    total_amount: float | None
    currency: str | None
    po_number: str | None
    approval_decision: str | None
    submitted_at: str
    updated_at: str
    original_filename: str


class FieldAccuracyMetric(BaseModel):
    field: str
    accuracy_pct: float
    sample_size: int
    note: str | None = None


class AccuracyReport(BaseModel):
    overall_accuracy_pct: float
    sample_size: int
    fields: list[FieldAccuracyMetric]
    note: str | None = None
