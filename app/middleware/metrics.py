"""
Custom CloudWatch metrics publisher.

Publishes request latency and status code metrics to the
InvoiceIQ/API namespace asynchronously so it never blocks requests.
Also exposes helpers for AI and processing metrics used by service layer.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

import boto3
from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.logging import get_logger

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

_ENABLED = settings.environment not in ("development", "test")
_NAMESPACE_API = "InvoiceIQ/API"
_NAMESPACE_PROCESSING = "InvoiceIQ/Processing"
_NAMESPACE_AI = "InvoiceIQ/AI"


def _get_client():
    kwargs = {"region_name": settings.aws_region}
    if settings.aws_endpoint_url:
        kwargs["endpoint_url"] = settings.aws_endpoint_url
    return boto3.client("cloudwatch", **kwargs)


def _put_metrics(metric_data: list[dict]) -> None:
    if not _ENABLED:
        return
    try:
        client = _get_client()
        # CloudWatch accepts max 20 metrics per call
        for i in range(0, len(metric_data), 20):
            batch = metric_data[i : i + 20]
            namespace = batch[0].get("_namespace", _NAMESPACE_API)
            clean = [{k: v for k, v in m.items() if k != "_namespace"} for m in batch]
            client.put_metric_data(Namespace=namespace, MetricData=clean)
    except ClientError as exc:
        logger.warning("cloudwatch_metric_failed", error=str(exc))


async def _put_metrics_async(metric_data: list[dict]) -> None:
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _put_metrics, metric_data)


# ── API Request Metrics ────────────────────────────────────────────────────────


async def record_request(
    method: str, path: str, status_code: int, duration_ms: float
) -> None:
    dimensions = [
        {"Name": "Method", "Value": method},
        {"Name": "Path", "Value": path},
        {"Name": "Environment", "Value": settings.environment},
    ]
    await _put_metrics_async([
        {
            "_namespace": _NAMESPACE_API,
            "MetricName": "RequestLatency",
            "Dimensions": dimensions,
            "Value": duration_ms,
            "Unit": "Milliseconds",
        },
        {
            "_namespace": _NAMESPACE_API,
            "MetricName": "RequestCount",
            "Dimensions": dimensions,
            "Value": 1,
            "Unit": "Count",
        },
        {
            "_namespace": _NAMESPACE_API,
            "MetricName": "ErrorCount",
            "Dimensions": dimensions,
            "Value": 1 if status_code >= 500 else 0,
            "Unit": "Count",
        },
    ])


# ── Invoice Processing Metrics ─────────────────────────────────────────────────


def record_invoice_status_change(
    tenant_id: str, from_status: str, to_status: str
) -> None:
    if not _ENABLED:
        return
    try:
        _put_metrics([{
            "_namespace": _NAMESPACE_PROCESSING,
            "MetricName": "StatusTransition",
            "Dimensions": [
                {"Name": "FromStatus", "Value": from_status},
                {"Name": "ToStatus", "Value": to_status},
                {"Name": "Environment", "Value": settings.environment},
            ],
            "Value": 1,
            "Unit": "Count",
        }])
    except Exception:
        pass


def record_processing_error(error_type: str) -> None:
    if not _ENABLED:
        return
    try:
        _put_metrics([{
            "_namespace": _NAMESPACE_PROCESSING,
            "MetricName": "ProcessingError",
            "Dimensions": [
                {"Name": "ErrorType", "Value": error_type},
                {"Name": "Environment", "Value": settings.environment},
            ],
            "Value": 1,
            "Unit": "Count",
        }])
    except Exception:
        pass


# ── AI / Bedrock Metrics ───────────────────────────────────────────────────────


def record_bedrock_invocation(
    model_id: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    cost_usd: float,
    success: bool,
) -> None:
    if not _ENABLED:
        return
    try:
        dims = [
            {"Name": "ModelId", "Value": model_id},
            {"Name": "Environment", "Value": settings.environment},
        ]
        _put_metrics([
            {"_namespace": _NAMESPACE_AI, "MetricName": "InvocationCount",
             "Dimensions": dims, "Value": 1, "Unit": "Count"},
            {"_namespace": _NAMESPACE_AI, "MetricName": "InvocationLatency",
             "Dimensions": dims, "Value": latency_ms, "Unit": "Milliseconds"},
            {"_namespace": _NAMESPACE_AI, "MetricName": "PromptTokens",
             "Dimensions": dims, "Value": prompt_tokens, "Unit": "Count"},
            {"_namespace": _NAMESPACE_AI, "MetricName": "CompletionTokens",
             "Dimensions": dims, "Value": completion_tokens, "Unit": "Count"},
            {"_namespace": _NAMESPACE_AI, "MetricName": "CostUSD",
             "Dimensions": dims, "Value": cost_usd, "Unit": "None"},
            {"_namespace": _NAMESPACE_AI, "MetricName": "InvocationErrors",
             "Dimensions": dims, "Value": 0 if success else 1, "Unit": "Count"},
        ])
    except Exception:
        pass
