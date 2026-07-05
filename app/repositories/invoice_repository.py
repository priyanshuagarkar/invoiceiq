"""
Invoice repository — all DynamoDB access for the invoices table.

Key design rules enforced here:
- Every query MUST include tenant_id in the key condition (tenant isolation).
- PK format: {tenant_id}#{invoice_id}  |  SK: INVOICE
- GSI keys are written on create and updated on status change.
- Never expose raw boto3 exceptions — always wrap in domain exceptions.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr, Key

from app.core.exceptions import (
    ConflictError,
    InvoiceNotFoundError,
    InvalidStateTransitionError,
)
from app.core.logging import get_logger
from app.schemas.invoice import (
    ALLOWED_TRANSITIONS,
    InvoiceListItem,
    InvoiceRecord,
    InvoiceStatus,
)

logger = get_logger(__name__)

_INVOICE_SK = "INVOICE"


def _pk(tenant_id: str, invoice_id: str) -> str:
    return f"{tenant_id}#{invoice_id}"


def _gsi1pk(tenant_id: str, status: str) -> str:
    return f"{tenant_id}#{status}"


def _gsi2pk(tenant_id: str, vendor_id: str) -> str:
    return f"{tenant_id}#{vendor_id}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _record_to_item(record: InvoiceRecord) -> dict[str, Any]:
    """Convert an InvoiceRecord to a DynamoDB item dict."""
    item: dict[str, Any] = {
        "PK": _pk(record.tenant_id, record.invoice_id),
        "SK": _INVOICE_SK,
        # GSI1: status-based queries
        "GSI1PK": _gsi1pk(record.tenant_id, record.status.value),
        "GSI1SK": record.submitted_at,
        "invoice_id": record.invoice_id,
        "tenant_id": record.tenant_id,
        "status": record.status.value,
        "submitted_by": record.submitted_by,
        "submitted_at": record.submitted_at,
        "updated_at": record.updated_at,
        "original_filename": record.original_filename,
        "s3_raw_key": record.s3_raw_key,
        "file_size_bytes": record.file_size_bytes,
        "content_type": record.content_type,
    }

    # Optional fields — only write when set (avoids sparse DynamoDB nulls)
    _optional_scalars = [
        "ocr_confidence",
        "vendor_name",
        "vendor_id",
        "invoice_number",
        "invoice_date",
        "due_date",
        "total_amount",
        "currency",
        "po_number",
        "extraction_confidence",
        "approval_decision",
        "routing_reason",
        "processing_summary",
        "erp_posted_at",
        "error_message",
    ]
    for field in _optional_scalars:
        value = getattr(record, field, None)
        if value is not None:
            item[field] = value

    if record.line_items:
        item["line_items"] = json.dumps(record.line_items)

    if record.failed_rules:
        item["failed_rules"] = record.failed_rules

    if record.validation_result:
        item["validation_result"] = record.validation_result.model_dump()

    if record.duplicate_result:
        item["duplicate_result"] = record.duplicate_result.model_dump()

    if record.po_match_result:
        item["po_match_result"] = record.po_match_result.model_dump()

    # GSI2: vendor-based queries (written only when vendor_id is known)
    if record.vendor_id:
        item["GSI2PK"] = _gsi2pk(record.tenant_id, record.vendor_id)
        item["GSI2SK"] = record.submitted_at

    return item


def _item_to_record(item: dict[str, Any]) -> InvoiceRecord:
    """Convert a raw DynamoDB item dict to an InvoiceRecord."""
    # Deserialise nested JSON strings
    line_items = []
    if "line_items" in item:
        raw = item["line_items"]
        line_items = json.loads(raw) if isinstance(raw, str) else raw

    validation_result = None
    if "validation_result" in item:
        from app.schemas.invoice import ValidationResult
        validation_result = ValidationResult(**item["validation_result"])

    duplicate_result = None
    if "duplicate_result" in item:
        from app.schemas.invoice import DuplicateResult
        duplicate_result = DuplicateResult(**item["duplicate_result"])

    po_match_result = None
    if "po_match_result" in item:
        from app.schemas.invoice import POMatchResult
        po_match_result = POMatchResult(**item["po_match_result"])

    return InvoiceRecord(
        invoice_id=item["invoice_id"],
        tenant_id=item["tenant_id"],
        status=InvoiceStatus(item["status"]),
        submitted_by=item["submitted_by"],
        submitted_at=item["submitted_at"],
        updated_at=item["updated_at"],
        original_filename=item["original_filename"],
        s3_raw_key=item["s3_raw_key"],
        file_size_bytes=int(item["file_size_bytes"]),
        content_type=item["content_type"],
        ocr_confidence=float(item["ocr_confidence"]) if "ocr_confidence" in item else None,
        vendor_name=item.get("vendor_name"),
        vendor_id=item.get("vendor_id"),
        invoice_number=item.get("invoice_number"),
        invoice_date=item.get("invoice_date"),
        due_date=item.get("due_date"),
        total_amount=float(item["total_amount"]) if "total_amount" in item else None,
        currency=item.get("currency"),
        po_number=item.get("po_number"),
        line_items=line_items,
        extraction_confidence=float(item["extraction_confidence"]) if "extraction_confidence" in item else None,
        validation_result=validation_result,
        failed_rules=item.get("failed_rules", []),
        duplicate_result=duplicate_result,
        po_match_result=po_match_result,
        approval_decision=item.get("approval_decision"),
        routing_reason=item.get("routing_reason"),
        processing_summary=item.get("processing_summary"),
        erp_posted_at=item.get("erp_posted_at"),
        error_message=item.get("error_message"),
    )


class InvoiceRepository:
    """
    All DynamoDB operations for the invoices table.

    Receives the DynamoDB resource and table name via constructor injection
    so the dependency is replaceable in tests.
    """

    def __init__(self, dynamodb_resource: Any, table_name: str) -> None:
        self._table = dynamodb_resource.Table(table_name)
        self._table_name = table_name

    def create(self, record: InvoiceRecord) -> InvoiceRecord:
        """Write a new invoice record. Fails if invoice_id already exists."""
        item = _record_to_item(record)
        try:
            self._table.put_item(
                Item=item,
                ConditionExpression=Attr("PK").not_exists(),
            )
        except self._table.meta.client.exceptions.ConditionalCheckFailedException:
            raise ConflictError(f"Invoice {record.invoice_id} already exists.")

        logger.info(
            "invoice_created",
            invoice_id=record.invoice_id,
            tenant_id=record.tenant_id,
            status=record.status.value,
        )
        return record

    def get_by_id(self, tenant_id: str, invoice_id: str) -> InvoiceRecord:
        """Return an invoice record or raise InvoiceNotFoundError."""
        response = self._table.get_item(
            Key={"PK": _pk(tenant_id, invoice_id), "SK": _INVOICE_SK}
        )
        item = response.get("Item")
        if not item or "deleted_at" in item:
            raise InvoiceNotFoundError(f"Invoice {invoice_id} not found.")
        return _item_to_record(item)

    def update_status(
        self,
        tenant_id: str,
        invoice_id: str,
        new_status: InvoiceStatus,
        extra_attrs: dict[str, Any] | None = None,
    ) -> InvoiceRecord:
        """
        Transition an invoice to a new status.

        Validates the transition is legal, then atomically updates DynamoDB
        and refreshes GSI1PK so status-based queries remain consistent.
        """
        record = self.get_by_id(tenant_id, invoice_id)
        current_status = record.status

        allowed = ALLOWED_TRANSITIONS.get(current_status, set())
        if new_status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot transition invoice from {current_status.value} to {new_status.value}."
            )

        now = _now_iso()
        # Build UpdateExpression dynamically
        update_parts = [
            "SET #st = :st",
            "GSI1PK = :gsi1pk",
            "updated_at = :now",
        ]
        expr_names = {"#st": "status"}
        expr_values: dict[str, Any] = {
            ":st": new_status.value,
            ":gsi1pk": _gsi1pk(tenant_id, new_status.value),
            ":now": now,
        }

        if extra_attrs:
            for k, v in extra_attrs.items():
                safe_name = f"#{k}"
                update_parts.append(f"{safe_name} = :{k}")
                expr_names[safe_name] = k
                expr_values[f":{k}"] = v

        self._table.update_item(
            Key={"PK": _pk(tenant_id, invoice_id), "SK": _INVOICE_SK},
            UpdateExpression=", ".join(update_parts),
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
        )

        logger.info(
            "invoice_status_updated",
            invoice_id=invoice_id,
            tenant_id=tenant_id,
            from_status=current_status.value,
            to_status=new_status.value,
        )

        return self.get_by_id(tenant_id, invoice_id)

    def soft_delete(self, tenant_id: str, invoice_id: str) -> None:
        """Mark an invoice as deleted by setting deleted_at. Does not change status."""
        now = _now_iso()
        self._table.update_item(
            Key={"PK": _pk(tenant_id, invoice_id), "SK": _INVOICE_SK},
            UpdateExpression="SET deleted_at = :d, updated_at = :u",
            ExpressionAttributeValues={":d": now, ":u": now},
            ConditionExpression=Attr("PK").exists(),
        )
        logger.info(
            "invoice_soft_deleted",
            invoice_id=invoice_id,
            tenant_id=tenant_id,
        )

    def list(
        self,
        tenant_id: str,
        status: InvoiceStatus | None = None,
        limit: int = 20,
        cursor: str | None = None,
    ) -> tuple[list[InvoiceListItem], str | None]:
        """
        Return paginated invoice list for a tenant.

        When status is provided, queries GSI1 (StatusIndex).
        Otherwise does a GSI1 query across all statuses (less efficient —
        reserved for admin dashboards where status filter is not specified).
        """
        limit = min(max(1, limit), 100)

        if status is not None:
            kwargs: dict[str, Any] = {
                "IndexName": "StatusIndex",
                "KeyConditionExpression": Key("GSI1PK").eq(_gsi1pk(tenant_id, status.value)),
                "ScanIndexForward": False,  # newest first
                "Limit": limit,
            }
            if cursor:
                import base64
                try:
                    last_key = json.loads(base64.b64decode(cursor).decode())
                    kwargs["ExclusiveStartKey"] = last_key
                except Exception:
                    pass  # ignore invalid cursors; start from beginning

            response = self._table.query(**kwargs)
        else:
            # Scan all statuses by doing a prefix query on PK
            kwargs = {
                "KeyConditionExpression": Key("PK").begins_with(f"{tenant_id}#"),
                "FilterExpression": Attr("SK").eq(_INVOICE_SK),
                "Limit": limit,
                "ScanIndexForward": False,
            }
            if cursor:
                import base64
                try:
                    last_key = json.loads(base64.b64decode(cursor).decode())
                    kwargs["ExclusiveStartKey"] = last_key
                except Exception:
                    pass

            response = self._table.query(**kwargs)

        items = [_item_to_record(item) for item in response.get("Items", [])]
        list_items = [
            InvoiceListItem(
                invoice_id=r.invoice_id,
                status=r.status,
                submitted_at=r.submitted_at,
                updated_at=r.updated_at,
                original_filename=r.original_filename,
                vendor_name=r.vendor_name,
                total_amount=r.total_amount,
                currency=r.currency,
            )
            for r in items
        ]

        next_cursor: str | None = None
        if last_evaluated := response.get("LastEvaluatedKey"):
            import base64
            next_cursor = base64.b64encode(json.dumps(last_evaluated).encode()).decode()

        return list_items, next_cursor
