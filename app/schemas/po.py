"""Purchase Order Pydantic schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class POLineItem(BaseModel):
    po_line_number: str
    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float
    gl_code: str | None = None


class PORecord(BaseModel):
    """Maps to a single DynamoDB item in the POs table."""

    po_id: str
    tenant_id: str
    po_number: str
    vendor_id: str | None = None
    vendor_name: str | None = None
    issue_date: str  # ISO 8601
    expiry_date: str | None = None  # ISO 8601
    total_amount: float
    remaining_amount: float
    currency: str
    status: str = "OPEN"  # OPEN | PARTIALLY_MATCHED | FULLY_MATCHED | CLOSED
    line_items: list[POLineItem] = Field(default_factory=list)
    created_at: str
    updated_at: str


class POResponse(BaseModel):
    po_id: str
    po_number: str
    vendor_id: str | None = None
    vendor_name: str | None = None
    issue_date: str
    expiry_date: str | None = None
    total_amount: float
    remaining_amount: float
    currency: str
    status: str
    line_items: list[POLineItem]
