"""
Document repository — S3 access for invoice files.

Raw uploads:  {raw_bucket}/invoices/{tenant_id}/{invoice_id}/{filename}
Processed:    {processed_bucket}/invoices/{tenant_id}/{invoice_id}/result.json
Graph state:  {processed_bucket}/graph-state/{tenant_id}/{invoice_id}.json
"""

from __future__ import annotations

import json
from typing import Any

from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger

logger = get_logger(__name__)

_ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/tiff",
}

_MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


class DocumentRepository:
    """
    S3 operations for invoice documents.

    The s3_client is injected so it can be swapped with a mock or LocalStack
    client without changing this class.
    """

    def __init__(
        self,
        s3_client: Any,
        raw_bucket: str,
        processed_bucket: str,
    ) -> None:
        self._s3 = s3_client
        self._raw_bucket = raw_bucket
        self._processed_bucket = processed_bucket

    # ── Raw Document ──────────────────────────────────────────────────────────

    def upload_raw(
        self,
        tenant_id: str,
        invoice_id: str,
        filename: str,
        content: bytes,
        content_type: str,
    ) -> str:
        """
        Upload a raw invoice document to S3.
        Returns the S3 key for later retrieval by the worker.
        """
        key = f"invoices/{tenant_id}/{invoice_id}/{filename}"
        try:
            self._s3.put_object(
                Bucket=self._raw_bucket,
                Key=key,
                Body=content,
                ContentType=content_type,
                Metadata={
                    "tenant-id": tenant_id,
                    "invoice-id": invoice_id,
                    "original-filename": filename,
                },
            )
        except Exception as exc:
            raise ExternalServiceError(
                f"Failed to upload document to S3: {exc}"
            ) from exc

        logger.info(
            "document_uploaded",
            bucket=self._raw_bucket,
            key=key,
            size_bytes=len(content),
            tenant_id=tenant_id,
            invoice_id=invoice_id,
        )
        return key

    def get_raw(self, s3_key: str) -> bytes:
        """Download a raw document from S3 and return its bytes."""
        try:
            response = self._s3.get_object(Bucket=self._raw_bucket, Key=s3_key)
            return response["Body"].read()
        except Exception as exc:
            # Covers NoSuchKey (ClientError) and connection failures alike
            raise ExternalServiceError(
                f"Failed to download document from S3 ({s3_key}): {exc}"
            ) from exc

    # ── Processed Result ──────────────────────────────────────────────────────

    def put_processed(
        self,
        tenant_id: str,
        invoice_id: str,
        data: dict[str, Any],
    ) -> str:
        """Write a processing result JSON to the processed bucket. Returns key."""
        key = f"invoices/{tenant_id}/{invoice_id}/result.json"
        try:
            self._s3.put_object(
                Bucket=self._processed_bucket,
                Key=key,
                Body=json.dumps(data, default=str).encode(),
                ContentType="application/json",
                Metadata={
                    "tenant-id": tenant_id,
                    "invoice-id": invoice_id,
                },
            )
        except Exception as exc:
            raise ExternalServiceError(
                f"Failed to write processed result to S3: {exc}"
            ) from exc

        return key

    # ── Graph State ───────────────────────────────────────────────────────────

    def save_graph_state(
        self,
        tenant_id: str,
        invoice_id: str,
        state: dict[str, Any],
    ) -> str:
        """
        Serialise the LangGraph state to S3 before a human-review pause.
        Allows the graph to be resumed after an approval callback.
        """
        key = f"graph-state/{tenant_id}/{invoice_id}.json"
        try:
            self._s3.put_object(
                Bucket=self._processed_bucket,
                Key=key,
                Body=json.dumps(state, default=str).encode(),
                ContentType="application/json",
            )
        except Exception as exc:
            raise ExternalServiceError(
                f"Failed to save graph state to S3: {exc}"
            ) from exc

        logger.info(
            "graph_state_saved",
            key=key,
            tenant_id=tenant_id,
            invoice_id=invoice_id,
        )
        return key

    def load_graph_state(self, tenant_id: str, invoice_id: str) -> dict[str, Any]:
        """Load a previously saved graph state from S3."""
        key = f"graph-state/{tenant_id}/{invoice_id}.json"
        try:
            response = self._s3.get_object(Bucket=self._processed_bucket, Key=key)
            return json.loads(response["Body"].read())
        except Exception as exc:
            raise ExternalServiceError(
                f"Failed to load graph state from S3: {exc}"
            ) from exc

    # ── Validation Helpers ────────────────────────────────────────────────────

    @staticmethod
    def validate_file_type(content_type: str) -> None:
        """Raise UnsupportedFileTypeError if content_type is not allowed."""
        if content_type not in _ALLOWED_CONTENT_TYPES:
            from app.core.exceptions import UnsupportedFileTypeError
            raise UnsupportedFileTypeError(
                f"File type '{content_type}' is not supported. "
                f"Accepted: {sorted(_ALLOWED_CONTENT_TYPES)}"
            )

    @staticmethod
    def validate_file_size(size_bytes: int) -> None:
        """Raise FileTooLargeError if file exceeds the 10 MB limit."""
        if size_bytes > _MAX_FILE_SIZE:
            from app.core.exceptions import FileTooLargeError
            raise FileTooLargeError(
                f"File size {size_bytes:,} bytes exceeds the 10 MB limit."
            )
