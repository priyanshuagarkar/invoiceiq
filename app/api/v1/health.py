"""
Health check endpoints.

/health  — Liveness: is the process running?
/live    — Liveness alias (used by ECS container health checks)
/ready   — Readiness: can the service handle traffic? Checks downstream deps.
"""

from __future__ import annotations

import time
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.config import settings
from app.core.logging import get_logger

router = APIRouter(tags=["health"])
logger = get_logger(__name__)


class ServiceHealth(BaseModel):
    status: str  # "ok" | "degraded" | "down"
    latency_ms: float | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str


class ReadyResponse(BaseModel):
    status: str  # "ready" | "degraded" | "not_ready"
    services: dict[str, ServiceHealth]


def _check_dynamodb() -> ServiceHealth:
    """Verify DynamoDB reachability by listing tables."""
    try:
        kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_endpoint_url:
            kwargs["endpoint_url"] = settings.aws_endpoint_url

        client = boto3.client("dynamodb", **kwargs)
        start = time.monotonic()
        client.list_tables(Limit=1)
        latency = round((time.monotonic() - start) * 1000, 2)
        return ServiceHealth(status="ok", latency_ms=latency)
    except (BotoCoreError, ClientError, Exception) as exc:
        logger.warning("dynamodb_health_check_failed", error=str(exc))
        return ServiceHealth(status="down", error=str(exc))


def _check_sqs() -> ServiceHealth:
    """Verify SQS reachability."""
    if not settings.sqs_invoice_processing_queue_url:
        return ServiceHealth(status="degraded", error="SQS URL not configured")
    try:
        kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_endpoint_url:
            kwargs["endpoint_url"] = settings.aws_endpoint_url

        client = boto3.client("sqs", **kwargs)
        start = time.monotonic()
        client.get_queue_attributes(
            QueueUrl=settings.sqs_invoice_processing_queue_url,
            AttributeNames=["ApproximateNumberOfMessages"],
        )
        latency = round((time.monotonic() - start) * 1000, 2)
        return ServiceHealth(status="ok", latency_ms=latency)
    except (BotoCoreError, ClientError, Exception) as exc:
        logger.warning("sqs_health_check_failed", error=str(exc))
        return ServiceHealth(status="down", error=str(exc))


def _check_opensearch() -> ServiceHealth:
    """OpenSearch readiness — optional in development."""
    if not settings.opensearch_endpoint:
        return ServiceHealth(status="degraded", error="OpenSearch not configured")
    try:
        import httpx

        start = time.monotonic()
        response = httpx.get(f"{settings.opensearch_endpoint}/_cluster/health", timeout=3.0)
        latency = round((time.monotonic() - start) * 1000, 2)
        if response.status_code == 200:
            return ServiceHealth(status="ok", latency_ms=latency)
        return ServiceHealth(status="degraded", error=f"HTTP {response.status_code}")
    except Exception as exc:
        logger.warning("opensearch_health_check_failed", error=str(exc))
        return ServiceHealth(status="down", error=str(exc))


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness check",
    description="Returns 200 if the application process is running.",
)
async def health() -> HealthResponse:
    return HealthResponse(
        status="healthy",
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get(
    "/live",
    response_model=HealthResponse,
    summary="Liveness check (alias)",
    description="ECS container health check target.",
)
async def live() -> HealthResponse:
    return HealthResponse(
        status="healthy",
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get(
    "/ready",
    response_model=ReadyResponse,
    summary="Readiness check",
    description="Returns 200 if all downstream services are reachable.",
)
async def ready() -> JSONResponse:
    services = {
        "dynamodb": _check_dynamodb(),
        "sqs": _check_sqs(),
        "opensearch": _check_opensearch(),
    }

    critical_down = any(
        svc.status == "down"
        for name, svc in services.items()
        if name in ("dynamodb",)  # DynamoDB is the only hard dependency at startup
    )

    if critical_down:
        overall = "not_ready"
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE
    elif any(svc.status == "degraded" for svc in services.values()):
        overall = "degraded"
        http_status = status.HTTP_200_OK
    else:
        overall = "ready"
        http_status = status.HTTP_200_OK

    logger.info("readiness_check", status=overall, services={k: v.status for k, v in services.items()})

    return JSONResponse(
        status_code=http_status,
        content=ReadyResponse(status=overall, services=services).model_dump(),
    )
