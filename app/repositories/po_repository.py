"""
Purchase Order Repository — DynamoDB CRUD.

DynamoDB key structure:
  PK: {tenant_id}#{po_id}
  SK: PO
  GSI1PK (PONumberIndex): {tenant_id}#{po_number}  GSI1SK: {po_id}
  GSI2PK (VendorPOIndex): {tenant_id}#{vendor_id}  GSI2SK: {status}#{issue_date}
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from app.core.exceptions import ConflictError, PONotFoundError
from app.core.logging import get_logger
from app.schemas.po import POLineItem, PORecord

logger = get_logger(__name__)


def _pk(tenant_id: str, po_id: str) -> str:
    return f"{tenant_id}#{po_id}"


def _gsi1pk(tenant_id: str, po_number: str) -> str:
    return f"{tenant_id}#{po_number}"


def _gsi2pk(tenant_id: str, vendor_id: str) -> str:
    return f"{tenant_id}#{vendor_id}"


def _record_to_item(record: PORecord) -> dict[str, Any]:
    line_items = [li.model_dump() for li in record.line_items]
    return {
        "PK": _pk(record.tenant_id, record.po_id),
        "SK": "PO",
        "GSI1PK": _gsi1pk(record.tenant_id, record.po_number),
        "GSI1SK": record.po_id,
        "GSI2PK": _gsi2pk(record.tenant_id, record.vendor_id) if record.vendor_id else None,
        "GSI2SK": f"{record.status}#{record.issue_date}",
        "po_id": record.po_id,
        "tenant_id": record.tenant_id,
        "po_number": record.po_number,
        "vendor_id": record.vendor_id,
        "vendor_name": record.vendor_name,
        "issue_date": record.issue_date,
        "expiry_date": record.expiry_date,
        "total_amount": Decimal(str(record.total_amount)),
        "remaining_amount": Decimal(str(record.remaining_amount)),
        "currency": record.currency,
        "status": record.status,
        "line_items": line_items,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def _item_to_record(item: dict[str, Any]) -> PORecord:
    line_items = [POLineItem(**li) for li in item.get("line_items", [])]
    return PORecord(
        po_id=item["po_id"],
        tenant_id=item["tenant_id"],
        po_number=item["po_number"],
        vendor_id=item.get("vendor_id"),
        vendor_name=item.get("vendor_name"),
        issue_date=item["issue_date"],
        expiry_date=item.get("expiry_date"),
        total_amount=float(item["total_amount"]),
        remaining_amount=float(item["remaining_amount"]),
        currency=item["currency"],
        status=item.get("status", "OPEN"),
        line_items=line_items,
        created_at=item["created_at"],
        updated_at=item["updated_at"],
    )


class PORepository:
    def __init__(self, dynamodb_resource, table_name: str):
        self._table = dynamodb_resource.Table(table_name)

    def create(
        self,
        tenant_id: str,
        po_number: str,
        total_amount: float,
        currency: str,
        issue_date: str,
        line_items: list[dict] | None = None,
        **kwargs,
    ) -> PORecord:
        po_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        parsed_line_items = [POLineItem(**li) for li in (line_items or [])]

        record = PORecord(
            po_id=po_id,
            tenant_id=tenant_id,
            po_number=po_number,
            total_amount=total_amount,
            remaining_amount=total_amount,
            currency=currency,
            issue_date=issue_date,
            line_items=parsed_line_items,
            created_at=now,
            updated_at=now,
            **kwargs,
        )
        item = {k: v for k, v in _record_to_item(record).items() if v is not None}

        try:
            self._table.put_item(
                Item=item,
                ConditionExpression=Attr("PK").not_exists(),
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConflictError(f"PO {po_id} already exists")
            raise

        logger.info("po_created", po_id=po_id, po_number=po_number, tenant_id=tenant_id)
        return record

    def get_by_id(self, tenant_id: str, po_id: str) -> PORecord:
        response = self._table.get_item(
            Key={"PK": _pk(tenant_id, po_id), "SK": "PO"}
        )
        item = response.get("Item")
        if not item:
            raise PONotFoundError(f"PO {po_id} not found")
        return _item_to_record(item)

    def get_by_po_number(self, tenant_id: str, po_number: str) -> PORecord | None:
        """Look up a PO by its business number. Returns None if not found."""
        response = self._table.query(
            IndexName="PONumberIndex",
            KeyConditionExpression=Key("GSI1PK").eq(_gsi1pk(tenant_id, po_number)),
            Limit=1,
        )
        items = response.get("Items", [])
        return _item_to_record(items[0]) if items else None

    def get_open_pos_for_vendor(
        self,
        tenant_id: str,
        vendor_id: str,
        limit: int = 10,
    ) -> list[PORecord]:
        """Return open POs for a vendor, sorted by status + date descending."""
        response = self._table.query(
            IndexName="VendorPOIndex",
            KeyConditionExpression=Key("GSI2PK").eq(_gsi2pk(tenant_id, vendor_id)),
            FilterExpression=Attr("status").eq("OPEN"),
            Limit=limit,
        )
        return [_item_to_record(i) for i in response.get("Items", [])]

    def update_remaining_amount(
        self,
        tenant_id: str,
        po_id: str,
        matched_amount: float,
    ) -> PORecord:
        """
        Reduce the remaining_amount and update status.
        Called by the ERP writer after a successful match.
        """
        now = datetime.now(timezone.utc).isoformat()
        response = self._table.update_item(
            Key={"PK": _pk(tenant_id, po_id), "SK": "PO"},
            UpdateExpression=(
                "SET remaining_amount = remaining_amount - :matched, "
                "updated_at = :now, "
                "#st = if_not_exists(#st, :open)"
            ),
            ExpressionAttributeNames={"#st": "status"},
            ExpressionAttributeValues={
                ":matched": Decimal(str(matched_amount)),
                ":now": now,
                ":open": "OPEN",
            },
            ConditionExpression=Attr("PK").exists(),
            ReturnValues="ALL_NEW",
        )
        return _item_to_record(response["Attributes"])
