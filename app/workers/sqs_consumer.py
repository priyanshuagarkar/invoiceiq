"""
SQS consumer — long-polling loop for the invoice processing queue.

Design:
  - Polls SQS with long polling (WaitTimeSeconds=20).
  - Extends message visibility while the LangGraph pipeline is running.
  - Deletes the message only on successful processing.
  - On error: logs, does NOT delete (SQS will redeliver up to maxReceiveCount,
    then moves to DLQ).
  - Handles SIGTERM gracefully: finishes the current message, then exits.
"""

from __future__ import annotations

import json
import signal
import threading
import time
from typing import Any

import boto3

from app.core.config import settings
from app.core.logging import configure_logging, get_logger, set_correlation_id

logger = get_logger(__name__)

# How often to extend visibility while processing (seconds)
_HEARTBEAT_INTERVAL = 60
# Extended visibility on each heartbeat (must be < queue VisibilityTimeout=900)
_VISIBILITY_EXTENSION = 300


class SQSConsumer:
    """
    Long-polling SQS consumer.

    The message_handler callable receives the parsed message body dict
    and is responsible for all business logic.
    """

    def __init__(
        self,
        queue_url: str,
        message_handler,
        sqs_client: Any | None = None,
        max_messages: int = 1,
        wait_time_seconds: int = 20,
    ) -> None:
        self._queue_url = queue_url
        self._handler = message_handler
        self._sqs = sqs_client or self._build_sqs_client()
        self._max_messages = max_messages
        self._wait_time_seconds = wait_time_seconds
        self._running = False
        self._shutdown_event = threading.Event()

    @staticmethod
    def _build_sqs_client() -> Any:
        kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_endpoint_url:
            kwargs["endpoint_url"] = settings.aws_endpoint_url
        return boto3.client("sqs", **kwargs)

    def start(self) -> None:
        """Begin the polling loop. Blocks until SIGTERM or stop() is called."""
        self._running = True
        self._register_signal_handlers()

        logger.info(
            "sqs_consumer_started",
            queue_url=self._queue_url,
        )

        while self._running and not self._shutdown_event.is_set():
            try:
                self._poll_once()
            except Exception as exc:
                logger.error("sqs_consumer_poll_error", error=str(exc))
                time.sleep(5)  # brief back-off on unexpected errors

        logger.info("sqs_consumer_stopped")

    def stop(self) -> None:
        """Signal the consumer to finish the current message and exit."""
        self._running = False
        self._shutdown_event.set()

    def _register_signal_handlers(self) -> None:
        def handle_sigterm(signum, frame):
            logger.info("sqs_consumer_sigterm_received")
            self.stop()

        signal.signal(signal.SIGTERM, handle_sigterm)
        signal.signal(signal.SIGINT, handle_sigterm)

    def _poll_once(self) -> None:
        """Receive up to max_messages messages and process each sequentially."""
        response = self._sqs.receive_message(
            QueueUrl=self._queue_url,
            MaxNumberOfMessages=self._max_messages,
            WaitTimeSeconds=self._wait_time_seconds,
            AttributeNames=["ApproximateReceiveCount"],
            MessageAttributeNames=["All"],
        )

        messages = response.get("Messages", [])
        if not messages:
            return  # empty poll — try again

        for raw_message in messages:
            self._process_message(raw_message)

    def _process_message(self, raw_message: dict[str, Any]) -> None:
        receipt_handle = raw_message["ReceiptHandle"]
        body_str = raw_message.get("Body", "{}")
        receive_count = int(
            raw_message.get("Attributes", {}).get("ApproximateReceiveCount", "1")
        )

        try:
            body = json.loads(body_str)
        except json.JSONDecodeError as exc:
            logger.error(
                "sqs_consumer_invalid_json",
                receipt_handle=receipt_handle,
                error=str(exc),
            )
            self._delete_message(receipt_handle)  # unprocessable — remove from queue
            return

        correlation_id = body.get("correlation_id", "")
        set_correlation_id(correlation_id)

        logger.info(
            "sqs_message_received",
            message_type=body.get("message_type"),
            invoice_id=body.get("invoice_id"),
            tenant_id=body.get("tenant_id"),
            receive_count=receive_count,
        )

        # Start heartbeat thread to keep the message invisible while processing
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat_loop,
            args=(receipt_handle, heartbeat_stop),
            daemon=True,
        )
        heartbeat.start()

        try:
            self._handler(body)
            self._delete_message(receipt_handle)
            logger.info(
                "sqs_message_processed",
                invoice_id=body.get("invoice_id"),
            )
        except Exception as exc:
            logger.error(
                "sqs_message_processing_failed",
                invoice_id=body.get("invoice_id"),
                receive_count=receive_count,
                error=str(exc),
                exc_info=True,
            )
            # Do NOT delete — let SQS redeliver up to maxReceiveCount then DLQ
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=5)

    def _heartbeat_loop(
        self,
        receipt_handle: str,
        stop_event: threading.Event,
    ) -> None:
        """Extend message visibility at regular intervals."""
        while not stop_event.wait(timeout=_HEARTBEAT_INTERVAL):
            try:
                self._sqs.change_message_visibility(
                    QueueUrl=self._queue_url,
                    ReceiptHandle=receipt_handle,
                    VisibilityTimeout=_VISIBILITY_EXTENSION,
                )
            except Exception as exc:
                logger.warning("sqs_heartbeat_failed", error=str(exc))

    def _delete_message(self, receipt_handle: str) -> None:
        try:
            self._sqs.delete_message(
                QueueUrl=self._queue_url,
                ReceiptHandle=receipt_handle,
            )
        except Exception as exc:
            logger.warning("sqs_delete_message_failed", error=str(exc))
