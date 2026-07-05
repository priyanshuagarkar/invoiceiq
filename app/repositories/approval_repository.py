"""
Approval DynamoDB repository.

Table key structure:
  PK: {tenant_id}#{approval_id}  SK: APPROVAL
  GSI1 (InvoiceApprovalIndex): PK={tenant_id}#{invoice_id}  SK={created_at}
  GSI2 (PendingApprovalIndex):  PK={tenant_id}#{assigned_role}  SK={status}#{created_at}
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from boto3.dynamodb.conditions import Attr, Key

from app.core.logging import get_logger
from app.schemas.approval import ApprovalRecord

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

_SLA_HOURS = 72
_MAX_PAGE_SIZE = 50


class ApprovalRepository:
    def __init__(self, dynamodb_resource: Any, table_name: str) -> None:
        self._table = dynamodb_resource.Table(table_name)
        self._table_name = table_name

    # ── Write ──────────────────────────────────────────────────────────────────

    def create(self, record: ApprovalRecord) -> ApprovalRecord:
        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(hours=_SLA_HOURS)).isoformat()

        item = {
            "PK": f"{record.tenant_id}#{record.approval_id}",
            "SK": "APPROVAL",
            # GSI1 — lookup all approvals for an invoice
            "GSI1PK": f"{record.tenant_id}#{record.invoice_id}",
            "GSI1SK": record.created_at,
            # GSI2 — lookup pending approvals by role
            "GSI2PK": f"{record.tenant_id}#{record.assigned_role}",
            "GSI2SK": f"{record.status}#{record.created_at}",
            **record.model_dump(exclude_none=False),
            "expires_at": expires_at,
        }
        self._table.put_item(Item=item)

        logger.info(
            "approval_created",
            approval_id=record.approval_id,
            invoice_id=record.invoice_id,
            assigned_role=record.assigned_role,
        )
        return record.model_copy(update={"expires_at": expires_at})

    def update_action(
        self,
        tenant_id: str,
        approval_id: str,
        status: str,
        action_by: str,
        *,
        rejection_reason: str | None = None,
        notes: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        # Also update the GSI2 sort key so queries filter correctly
        expr = "SET #s = :s, action_by = :ab, action_at = :aa, GSI2SK = :gsi2sk, updated_at = :ua"
        values: dict[str, Any] = {
            ":s": status,
            ":ab": action_by,
            ":aa": now,
            ":gsi2sk": f"{status}#",
            ":ua": now,
        }
        if rejection_reason is not None:
            expr += ", rejection_reason = :rr"
            values[":rr"] = rejection_reason
        if notes is not None:
            expr += ", notes = :n"
            values[":n"] = notes

        self._table.update_item(
            Key={"PK": f"{tenant_id}#{approval_id}", "SK": "APPROVAL"},
            UpdateExpression=expr,
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues=values,
            ConditionExpression=Attr("PK").exists(),
        )
        logger.info(
            "approval_action_updated",
            approval_id=approval_id,
            status=status,
            action_by=action_by,
        )

    def update_task_token(
        self,
        tenant_id: str,
        approval_id: str,
        task_token: str,
        execution_arn: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self._table.update_item(
            Key={"PK": f"{tenant_id}#{approval_id}", "SK": "APPROVAL"},
            UpdateExpression="SET task_token = :tt, step_fn_execution_arn = :arn, updated_at = :ua",
            ExpressionAttributeValues={
                ":tt": task_token,
                ":arn": execution_arn,
                ":ua": now,
            },
        )

    # ── Read ───────────────────────────────────────────────────────────────────

    def get_by_id(self, tenant_id: str, approval_id: str) -> ApprovalRecord | None:
        resp = self._table.get_item(
            Key={"PK": f"{tenant_id}#{approval_id}", "SK": "APPROVAL"}
        )
        item = resp.get("Item")
        if not item:
            return None
        return self._to_record(item)

    def get_pending_for_role(
        self,
        tenant_id: str,
        role: str,
        limit: int = _MAX_PAGE_SIZE,
    ) -> list[ApprovalRecord]:
        resp = self._table.query(
            IndexName="PendingApprovalIndex",
            KeyConditionExpression=(
                Key("GSI2PK").eq(f"{tenant_id}#{role}")
                & Key("GSI2SK").begins_with("PENDING#")
            ),
            Limit=limit,
            ScanIndexForward=False,  # newest first
        )
        return [self._to_record(i) for i in resp.get("Items", [])]

    def get_for_invoice(self, tenant_id: str, invoice_id: str) -> list[ApprovalRecord]:
        resp = self._table.query(
            IndexName="InvoiceApprovalIndex",
            KeyConditionExpression=Key("GSI1PK").eq(f"{tenant_id}#{invoice_id}"),
            ScanIndexForward=False,
        )
        return [self._to_record(i) for i in resp.get("Items", [])]

    # ── Private ────────────────────────────────────────────────────────────────

    @staticmethod
    def _to_record(item: dict[str, Any]) -> ApprovalRecord:
        item = {k: v for k, v in item.items() if not k.startswith("GSI")}
        item.pop("PK", None)
        item.pop("SK", None)
        return ApprovalRecord(**item)
