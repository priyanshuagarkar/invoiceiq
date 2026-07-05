"""Vendor Pydantic schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class VendorRecord(BaseModel):
    """Maps to a single DynamoDB item in the vendors table."""

    vendor_id: str
    tenant_id: str
    name: str
    address: str | None = None
    tax_id: str | None = None
    contact_email: str | None = None
    payment_terms: str | None = None  # e.g. "NET30"
    is_active: bool = True
    approved_at: str | None = None
    approved_by: str | None = None
    created_at: str
    updated_at: str


class VendorCreateRequest(BaseModel):
    name: str
    address: str | None = None
    tax_id: str | None = None
    contact_email: str | None = None
    payment_terms: str | None = None


class VendorUpdateRequest(BaseModel):
    address: str | None = None
    contact_email: str | None = None
    payment_terms: str | None = None
    is_active: bool | None = None


class VendorResponse(BaseModel):
    vendor_id: str
    name: str
    address: str | None = None
    tax_id: str | None = None
    contact_email: str | None = None
    payment_terms: str | None = None
    is_active: bool
    approved_at: str | None = None
    created_at: str
    updated_at: str


class VendorListResponse(BaseModel):
    items: list[VendorResponse]
    count: int
    next_cursor: str | None = None


class VendorSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=20)
    active_only: bool = True
