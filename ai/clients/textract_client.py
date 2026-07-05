"""
Textract client — singleton wrapper around the boto3 Textract client.

Provides:
  - analyze_expense(s3_bucket, s3_key) → raw Textract AnalyzeExpense response
  - extract_fields(response) → list of (label, value, confidence) dicts

Textract is synchronous for single-page and low-volume use cases.
For high-volume / multi-page documents, switch to StartExpenseAnalysis
(async) in a future milestone.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.exceptions import TextractError
from app.core.logging import get_logger

logger = get_logger(__name__)


@lru_cache(maxsize=1)
def _get_textract_client(endpoint_url: str | None, region: str):
    """Process-lifetime singleton Textract client."""
    kwargs: dict[str, Any] = {
        "region_name": region,
        "config": Config(retries={"max_attempts": 3, "mode": "adaptive"}),
    }
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("textract", **kwargs)


class TextractClient:
    """
    Thin wrapper that converts boto3 Textract responses into a normalised
    field list and computes an aggregate confidence score.
    """

    def __init__(
        self,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
    ) -> None:
        self._client = _get_textract_client(endpoint_url, region)

    def analyze_expense(self, s3_bucket: str, s3_key: str) -> dict[str, Any]:
        """
        Call Textract AnalyzeExpense on an S3 object.
        Returns the raw API response for downstream parsing.
        Raises TextractError on API failure.
        """
        logger.info(
            "textract_analyze_expense_start",
            bucket=s3_bucket,
            key=s3_key,
        )
        try:
            response = self._client.analyze_expense(
                Document={"S3Object": {"Bucket": s3_bucket, "Name": s3_key}}
            )
        except ClientError as exc:
            error_code = exc.response["Error"]["Code"]
            raise TextractError(
                f"Textract AnalyzeExpense failed ({error_code}): {exc}"
            ) from exc

        logger.info(
            "textract_analyze_expense_complete",
            bucket=s3_bucket,
            key=s3_key,
            expense_doc_count=len(response.get("ExpenseDocuments", [])),
        )
        return response

    @staticmethod
    def extract_fields(
        response: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], float]:
        """
        Flatten the Textract AnalyzeExpense response into a list of field dicts.

        Returns:
            fields: [{"label": str, "value": str, "confidence": float}, ...]
            min_confidence: lowest confidence across all summary fields (0.0–1.0)
        """
        fields: list[dict[str, Any]] = []
        confidences: list[float] = []

        for expense_doc in response.get("ExpenseDocuments", []):
            # Summary fields (e.g. VENDOR_NAME, INVOICE_RECEIPT_DATE, TOTAL)
            for field in expense_doc.get("SummaryFields", []):
                label_block = field.get("Type", {})
                value_block = field.get("ValueDetection", {})

                label = label_block.get("Text", "UNKNOWN")
                value = value_block.get("Text", "")
                confidence = round(value_block.get("Confidence", 0.0) / 100.0, 4)

                fields.append(
                    {"label": label, "value": value, "confidence": confidence}
                )
                if value:  # only count non-empty values toward min confidence
                    confidences.append(confidence)

            # Line items
            for line_item_group in expense_doc.get("LineItemGroups", []):
                for line_item in line_item_group.get("LineItems", []):
                    row: dict[str, str] = {}
                    for expense_field in line_item.get("LineItemExpenseFields", []):
                        label = expense_field.get("Type", {}).get("Text", "")
                        value = expense_field.get("ValueDetection", {}).get("Text", "")
                        if label and value:
                            row[label] = value

                    if row:
                        fields.append(
                            {"label": "LINE_ITEM", "value": str(row), "confidence": 1.0}
                        )

        min_confidence = min(confidences) if confidences else 0.0
        return fields, min_confidence


def get_textract_client() -> TextractClient:
    """Return the configured Textract client for the current environment."""
    return TextractClient(
        endpoint_url=settings.aws_endpoint_url,
        region=settings.aws_region,
    )
