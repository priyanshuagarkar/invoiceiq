"""
Invoice worker — receives SQS messages and drives the LangGraph pipeline.

Message types:
  process_invoice    — new invoice; runs the full LangGraph pipeline
  approval_callback  — approval action taken; resumes pipeline from ERP writer

Lifecycle per process_invoice message:
  1. Parse the InvoiceProcessingMessage from SQS body.
  2. Build initial InvoiceGraphState from message fields.
  3. Run the graph; each node updates DynamoDB status as it runs.
  4. Log final state.

Lifecycle per approval_callback message:
  1. Load graph state JSON from S3 (saved by human_review_node).
  2. Inject approval action fields into state.
  3. If approved → call erp_writer_node directly.
  4. If rejected/expired → update invoice status in DynamoDB only.

Entry point for the ECS worker task:
  python -m app.workers.sqs_consumer  (calls main() from this module)
"""

from __future__ import annotations

import functools
import json
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.repositories.document_repository import DocumentRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import InvoiceProcessingMessage, InvoiceStatus
from app.workers.sqs_consumer import SQSConsumer

logger = get_logger(__name__)

_STATE_KEY_TEMPLATE = "graph-state/{tenant_id}/{invoice_id}.json"


def _build_dependencies():
    """Initialise all repository and client instances once per process."""
    import boto3

    boto_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        boto_kwargs["endpoint_url"] = settings.aws_endpoint_url

    dynamodb = boto3.resource("dynamodb", **boto_kwargs)
    s3 = boto3.client("s3", **boto_kwargs)

    invoice_repo = InvoiceRepository(dynamodb, settings.dynamodb_invoices_table)
    document_repo = DocumentRepository(
        s3,
        settings.s3_invoices_raw_bucket,
        settings.s3_invoices_processed_bucket,
    )
    return invoice_repo, document_repo, s3


def _build_ocr_node_fn(invoice_repo: InvoiceRepository):
    """Create a partially-applied OCR node function bound to this worker's repo."""
    from ai.clients.textract_client import TextractClient
    from ai.nodes.ocr_node import ocr_node

    textract_client = TextractClient(
        endpoint_url=settings.aws_endpoint_url,
        region=settings.aws_region,
    )

    return functools.partial(
        ocr_node,
        textract_client=textract_client,
        invoice_repo=invoice_repo,
    )


def handle_invoice_message(
    body: dict[str, Any],
    *,
    invoice_repo: InvoiceRepository,
    ocr_node_fn,
) -> None:
    """
    Process a single invoice processing message.

    Validates the message format, builds the initial graph state,
    then runs the compiled LangGraph pipeline synchronously.
    """
    # Parse and validate message
    try:
        message = InvoiceProcessingMessage(**body)
    except Exception as exc:
        logger.error("invoice_worker_invalid_message", error=str(exc), body=body)
        raise

    logger.info(
        "invoice_worker_processing",
        invoice_id=message.invoice_id,
        tenant_id=message.tenant_id,
        s3_key=message.s3_raw_key,
    )

    # Build initial graph state
    initial_state = {
        "invoice_id": message.invoice_id,
        "tenant_id": message.tenant_id,
        "correlation_id": message.correlation_id,
        "s3_raw_key": message.s3_raw_key,
        "original_filename": message.original_filename,
        "content_type": message.content_type,
        "current_node": "start",
        "pipeline_start_at": datetime.now(timezone.utc).isoformat(),
        "textract_response": None,
        "textract_fields": None,
        "ocr_confidence": None,
        "extracted_invoice": None,
        "extraction_confidence": None,
        "extraction_retry_count": 0,
        "validation_result": None,
        "failed_rules": [],
        "warnings": [],
        "vendor_record": None,
        "po_record": None,
        "duplicate_result": None,
        "po_match_result": None,
        "approval_decision": None,
        "routing_reason": None,
        "approval_task_token": None,
        "approval_action": None,
        "approved_by": None,
        "approved_at": None,
        "rejection_reason": None,
        "erp_payload": None,
        "processing_summary": None,
        "erp_posted_at": None,
        "error": None,
        "error_node": None,
        "pipeline_end_at": None,
    }

    # Run the LangGraph pipeline
    from ai.graph.invoice_graph import get_invoice_graph

    graph = get_invoice_graph(ocr_node_fn=ocr_node_fn)
    final_state = graph.invoke(initial_state)

    logger.info(
        "invoice_worker_pipeline_complete",
        invoice_id=message.invoice_id,
        final_status=final_state.get("current_node"),
        error=final_state.get("error"),
        ocr_confidence=final_state.get("ocr_confidence"),
    )


def handle_approval_callback(
    body: dict[str, Any],
    *,
    invoice_repo: InvoiceRepository,
    s3_client,
) -> None:
    """
    Resume the pipeline after a human approval action.

    Loads the persisted LangGraph state from S3, injects the approval
    outcome, and either calls erp_writer_node (approved) or marks the
    invoice rejected/expired.
    """
    invoice_id = body.get("invoice_id", "")
    tenant_id = body.get("tenant_id", "")
    action = body.get("action", "")
    action_by = body.get("action_by", "")
    action_at = body.get("action_at", datetime.now(timezone.utc).isoformat())
    rejection_reason = body.get("rejection_reason")

    logger.info(
        "approval_callback_received",
        invoice_id=invoice_id,
        action=action,
        action_by=action_by,
    )

    # Load persisted graph state from S3
    state_key = _STATE_KEY_TEMPLATE.format(tenant_id=tenant_id, invoice_id=invoice_id)
    state = _load_state_from_s3(state_key, s3_client) or {
        "invoice_id": invoice_id,
        "tenant_id": tenant_id,
    }

    state.update({
        "approval_action": action,
        "approved_by": action_by,
        "approved_at": action_at,
        "rejection_reason": rejection_reason,
    })

    if action == "approved":
        _resume_approved(state, invoice_repo=invoice_repo)
    else:
        terminal = InvoiceStatus.REJECTED if action == "rejected" else InvoiceStatus.FAILED
        try:
            invoice_repo.update_status(tenant_id, invoice_id, terminal)
        except Exception as exc:
            logger.warning(
                "approval_callback_status_update_failed",
                invoice_id=invoice_id,
                error=str(exc),
            )

    logger.info("approval_callback_complete", invoice_id=invoice_id, action=action)


def _resume_approved(state: dict[str, Any], *, invoice_repo) -> None:
    """Run erp_writer_node directly after approval."""
    import boto3

    from ai.clients.bedrock_client import get_bedrock_client
    from ai.nodes.erp_writer_node import erp_writer_node

    boto_kwargs: dict[str, Any] = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        boto_kwargs["endpoint_url"] = settings.aws_endpoint_url

    secrets = boto3.client("secretsmanager", **boto_kwargs)
    bedrock = get_bedrock_client()

    erp_writer_node(
        state,
        invoice_repo=invoice_repo,
        bedrock_client=bedrock,
        secrets_client=secrets,
    )


def _load_state_from_s3(key: str, s3_client) -> dict[str, Any] | None:
    if s3_client is None:
        return None
    try:
        resp = s3_client.get_object(
            Bucket=settings.s3_invoices_processed_bucket,
            Key=key,
        )
        return json.loads(resp["Body"].read())
    except Exception as exc:
        logger.warning("approval_callback_state_load_failed", key=key, error=str(exc))
        return None


def _dispatch(
    body: dict[str, Any],
    *,
    invoice_repo: InvoiceRepository,
    ocr_node_fn,
    s3_client,
) -> None:
    """Route SQS message to the correct handler based on message_type."""
    message_type = body.get("message_type", "process_invoice")
    if message_type == "approval_callback":
        handle_approval_callback(body, invoice_repo=invoice_repo, s3_client=s3_client)
    else:
        handle_invoice_message(body, invoice_repo=invoice_repo, ocr_node_fn=ocr_node_fn)


def main() -> None:
    """Entry point for the ECS worker task."""
    configure_logging(
        log_level=settings.log_level,
        environment=settings.environment,
    )
    logger.info("invoice_worker_starting", environment=settings.environment)

    invoice_repo, document_repo, s3_client = _build_dependencies()
    ocr_node_fn = _build_ocr_node_fn(invoice_repo)

    handler = functools.partial(
        _dispatch,
        invoice_repo=invoice_repo,
        ocr_node_fn=ocr_node_fn,
        s3_client=s3_client,
    )

    consumer = SQSConsumer(
        queue_url=settings.sqs_invoice_processing_queue_url,
        message_handler=handler,
    )
    consumer.start()


if __name__ == "__main__":
    main()
