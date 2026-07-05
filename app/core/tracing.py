"""
X-Ray tracing helpers for LangGraph nodes and Bedrock calls.

Usage in any node:
    with xray_subsegment("ocr_node", invoice_id=state["invoice_id"]):
        ... do work ...
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any

_ENABLED = os.getenv("ENVIRONMENT", "development") not in ("development", "test")


@contextmanager
def xray_subsegment(name: str, **annotations: Any):
    """Context manager that wraps work in an X-Ray sub-segment."""
    if not _ENABLED:
        yield
        return

    try:
        from aws_xray_sdk.core import xray_recorder

        with xray_recorder.in_subsegment(name) as subsegment:
            for key, value in annotations.items():
                subsegment.put_annotation(key, str(value))
            yield subsegment
    except Exception:
        yield


def annotate_bedrock_call(
    model_id: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    cost_usd: float,
) -> None:
    """Add Bedrock call metadata to the current X-Ray segment."""
    if not _ENABLED:
        return
    try:
        from aws_xray_sdk.core import xray_recorder

        segment = xray_recorder.current_segment()
        if segment:
            segment.put_metadata("bedrock_model", model_id, namespace="ai")
            segment.put_metadata("prompt_tokens", prompt_tokens, namespace="ai")
            segment.put_metadata("completion_tokens", completion_tokens, namespace="ai")
            segment.put_metadata("latency_ms", latency_ms, namespace="ai")
            segment.put_metadata("cost_usd", cost_usd, namespace="ai")
    except Exception:
        pass
