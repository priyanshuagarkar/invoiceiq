"""
X-Ray tracing middleware for FastAPI.

Wraps every HTTP request in an X-Ray segment so the full request path
(API → worker → Bedrock → DynamoDB) is visible in the AWS X-Ray service map.
Skips tracing for health-check endpoints to reduce noise.
"""

from __future__ import annotations

import os

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

_SKIP_PATHS = {"/health", "/live", "/ready"}

_XRAY_ENABLED = os.getenv("ENVIRONMENT", "development") not in ("development", "test")


class XRayMiddleware(BaseHTTPMiddleware):
    """Wrap each request in an X-Ray segment."""

    def __init__(self, app, service_name: str = "invoiceiq-api") -> None:
        super().__init__(app)
        self._service_name = service_name
        if _XRAY_ENABLED:
            self._setup_xray()

    def _setup_xray(self) -> None:
        try:
            from aws_xray_sdk.core import xray_recorder, patch_all
            from aws_xray_sdk.core.sampling.local.sampler import LocalSampler

            xray_recorder.configure(
                service=self._service_name,
                sampling=True,
                context_missing="LOG_ERROR",
            )
            patch_all()  # auto-patch boto3, requests, httpx
        except Exception:
            pass

    async def dispatch(self, request: Request, call_next):
        if not _XRAY_ENABLED or request.url.path in _SKIP_PATHS:
            return await call_next(request)

        try:
            from aws_xray_sdk.core import xray_recorder

            segment_name = f"{request.method} {request.url.path}"
            with xray_recorder.in_segment(segment_name) as segment:
                segment.put_http_meta("url", str(request.url))
                segment.put_http_meta("method", request.method)
                segment.put_annotation(
                    "correlation_id",
                    request.headers.get("X-Correlation-ID", ""),
                )

                response = await call_next(request)
                segment.put_http_meta("status", response.status_code)
                return response
        except Exception:
            return await call_next(request)
