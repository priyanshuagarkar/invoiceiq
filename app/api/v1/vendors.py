"""
Vendor API — CRUD + semantic search endpoints.

Routes:
  GET    /api/v1/vendors                   — list vendors
  POST   /api/v1/vendors                   — create vendor
  GET    /api/v1/vendors/{vendor_id}       — get vendor by id
  PATCH  /api/v1/vendors/{vendor_id}       — update vendor
  POST   /api/v1/vendors/search            — semantic search
"""

from __future__ import annotations

from typing import Annotated

import boto3
from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.core.exceptions import VendorNotFoundError
from app.repositories.vendor_repository import VendorRepository
from app.schemas.vendor import (
    VendorCreateRequest,
    VendorListResponse,
    VendorRecord,
    VendorResponse,
    VendorSearchRequest,
    VendorUpdateRequest,
)

router = APIRouter(prefix="/vendors", tags=["vendors"])

SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_vendor_repo(settings: SettingsDep) -> VendorRepository:
    dynamodb = boto3.resource(
        "dynamodb",
        region_name=settings.aws_region,
        endpoint_url=settings.aws_endpoint_url,
    )
    # OpenSearch client is optional — gracefully degraded in local dev
    try:
        from ai.clients.opensearch_client import get_opensearch_client
        os_client = get_opensearch_client()
    except Exception:
        os_client = None

    return VendorRepository(
        dynamodb_resource=dynamodb,
        table_name=settings.dynamodb_vendors_table,
        opensearch_client=os_client,
    )


VendorRepoDep = Annotated[VendorRepository, Depends(get_vendor_repo)]

# Placeholder tenant_id until Cognito auth is wired in Milestone 5
_TEMP_TENANT_ID = "default"


@router.get("", response_model=VendorListResponse)
async def list_vendors(
    repo: VendorRepoDep,
    active_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None),
):
    items, next_cursor = repo.list(
        tenant_id=_TEMP_TENANT_ID,
        active_only=active_only,
        limit=limit,
        cursor=cursor,
    )
    return VendorListResponse(
        items=[_to_response(r) for r in items],
        count=len(items),
        next_cursor=next_cursor,
    )


@router.post("", response_model=VendorResponse, status_code=201)
async def create_vendor(body: VendorCreateRequest, repo: VendorRepoDep):
    record = repo.create(
        tenant_id=_TEMP_TENANT_ID,
        name=body.name,
        address=body.address,
        tax_id=body.tax_id,
        contact_email=body.contact_email,
        payment_terms=body.payment_terms,
    )
    return _to_response(record)


@router.get("/{vendor_id}", response_model=VendorResponse)
async def get_vendor(vendor_id: str, repo: VendorRepoDep):
    record = repo.get_by_id(tenant_id=_TEMP_TENANT_ID, vendor_id=vendor_id)
    return _to_response(record)


@router.patch("/{vendor_id}", response_model=VendorResponse)
async def update_vendor(
    vendor_id: str,
    body: VendorUpdateRequest,
    repo: VendorRepoDep,
):
    updates = body.model_dump(exclude_none=True)
    record = repo.update(
        tenant_id=_TEMP_TENANT_ID,
        vendor_id=vendor_id,
        updates=updates,
    )
    return _to_response(record)


@router.post("/search", response_model=VendorListResponse)
async def search_vendors(body: VendorSearchRequest, repo: VendorRepoDep):
    records = repo.semantic_search(
        tenant_id=_TEMP_TENANT_ID,
        query=body.query,
        limit=body.limit,
        active_only=body.active_only,
    )
    return VendorListResponse(
        items=[_to_response(r) for r in records],
        count=len(records),
        next_cursor=None,
    )


def _to_response(record: VendorRecord) -> VendorResponse:
    return VendorResponse(
        vendor_id=record.vendor_id,
        name=record.name,
        address=record.address,
        tax_id=record.tax_id,
        contact_email=record.contact_email,
        payment_terms=record.payment_terms,
        is_active=record.is_active,
        approved_at=record.approved_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )
