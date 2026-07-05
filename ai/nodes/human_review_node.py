"""
Human Review Node — pauses the LangGraph pipeline for human approval.

On entry:
  1. Serialize the current InvoiceGraphState to JSON and write to S3.
  2. Create an ApprovalRecord in DynamoDB (status=PENDING).
  3. Publish an SNS notification so the approver receives an email.
  4. Optionally start a Step Functions execution for 72-hour SLA tracking.
  5. Return partial state — the approval_action field is absent, so the
     conditional edge after this node routes to END (pipeline pauses).

On resume (new SQS message of type "approval_callback"):
  The invoice_worker loads the S3 state, injects the approval action,
  and calls erp_writer_node directly (for approved) or terminates (for rejected).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.approval import ApprovalRecord
from app.schemas.invoice import InvoiceStatus

logger = get_logger(__name__)

_STATE_KEY_TEMPLATE = "graph-state/{tenant_id}/{invoice_id}.json"


def human_review_node(
    state: dict,
    *,
    invoice_repo=None,
    approval_repo=None,
    s3_client=None,
    sns_client=None,
    sfn_client=None,
) -> dict:
    invoice_id = state.get("invoice_id", "")
    tenant_id = state.get("tenant_id", "")
    decision = state.get("approval_decision", "MANAGER_REVIEW")

    logger.info(
        "human_review_node_start",
        invoice_id=invoice_id,
        decision=decision,
    )

    # 1. Save state to S3 for resume after approval
    state_key = _STATE_KEY_TEMPLATE.format(tenant_id=tenant_id, invoice_id=invoice_id)
    _save_state_to_s3(state, state_key, s3_client)

    # 2. Create approval record in DynamoDB
    approval_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    extracted = state.get("extracted_invoice") or {}
    assigned_role = "CFO" if decision == "CFO_REVIEW" else "MANAGER"

    approval = ApprovalRecord(
        approval_id=approval_id,
        tenant_id=tenant_id,
        invoice_id=invoice_id,
        assigned_role=assigned_role,
        status="PENDING",
        routing_reason=state.get("routing_reason"),
        total_amount=extracted.get("total_amount"),
        currency=extracted.get("currency"),
        vendor_name=extracted.get("vendor_name"),
        created_at=now,
        updated_at=now,
    )

    if approval_repo:
        approval_repo.create(approval)

    # 3. Publish SNS notification
    _notify_approver(approval, sns_client)

    # 4. Optional: start Step Functions for SLA timeout tracking
    execution_arn: str | None = None
    if sfn_client and settings.step_functions_approval_arn:
        execution_arn = _start_sfn_execution(
            sfn_client,
            approval_id=approval_id,
            invoice_id=invoice_id,
            tenant_id=tenant_id,
        )

    logger.info(
        "human_review_node_paused",
        invoice_id=invoice_id,
        approval_id=approval_id,
        assigned_role=assigned_role,
        execution_arn=execution_arn,
    )

    # approval_action is intentionally absent — _route_after_human_review → END
    return {
        "current_node": "human_review",
        "approval_task_token": approval_id,  # used by approval service to look up record
    }


def _save_state_to_s3(state: dict, key: str, s3_client) -> None:
    if s3_client is None:
        logger.warning("human_review_no_s3_client", key=key)
        return
    try:
        s3_client.put_object(
            Bucket=settings.s3_invoices_processed_bucket,
            Key=key,
            Body=json.dumps(state, default=str),
            ContentType="application/json",
        )
        logger.info("human_review_state_saved", key=key)
    except Exception as exc:
        logger.error("human_review_state_save_failed", key=key, error=str(exc))


def _notify_approver(approval: ApprovalRecord, sns_client) -> None:
    if sns_client is None or not settings.sns_approval_topic_arn:
        logger.info("human_review_sns_skip", approval_id=approval.approval_id)
        return
    try:
        message = {
            "approval_id": approval.approval_id,
            "invoice_id": approval.invoice_id,
            "tenant_id": approval.tenant_id,
            "assigned_role": approval.assigned_role,
            "vendor_name": approval.vendor_name,
            "total_amount": approval.total_amount,
            "currency": approval.currency,
            "routing_reason": approval.routing_reason,
        }
        sns_client.publish(
            TopicArn=settings.sns_approval_topic_arn,
            Subject=f"Invoice Approval Required — {approval.vendor_name or approval.invoice_id}",
            Message=json.dumps(message),
            MessageAttributes={
                "assigned_role": {
                    "DataType": "String",
                    "StringValue": approval.assigned_role,
                }
            },
        )
        logger.info(
            "human_review_notification_sent",
            approval_id=approval.approval_id,
            assigned_role=approval.assigned_role,
        )
    except Exception as exc:
        logger.warning(
            "human_review_notification_failed",
            approval_id=approval.approval_id,
            error=str(exc),
        )


def _start_sfn_execution(
    sfn_client,
    *,
    approval_id: str,
    invoice_id: str,
    tenant_id: str,
) -> str | None:
    try:
        resp = sfn_client.start_execution(
            stateMachineArn=settings.step_functions_approval_arn,
            name=f"approval-{approval_id[:8]}",
            input=json.dumps({
                "approval_id": approval_id,
                "invoice_id": invoice_id,
                "tenant_id": tenant_id,
                "queue_url": settings.sqs_invoice_processing_queue_url,
            }),
        )
        return resp.get("executionArn")
    except Exception as exc:
        logger.warning(
            "human_review_sfn_start_failed",
            approval_id=approval_id,
            error=str(exc),
        )
        return None
