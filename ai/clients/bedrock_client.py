"""
Bedrock client — wraps boto3 bedrock-runtime for Claude 3.5 Sonnet.

Capabilities:
  - invoke_claude(): plain text generation
  - invoke_with_tool(): structured output via Anthropic tool_use

Retry strategy:
  - Retries on ThrottlingException, ServiceUnavailableException, RequestTimeout
  - Never retries on ValidationException (bad request — won't self-heal)
  - Exponential backoff: 1s, 2s, 4s (max 3 attempts)

Logging (every call):
  - model_id, prompt_tokens, completion_tokens, latency_ms, cost_usd
"""

from __future__ import annotations

import json
import time
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.exceptions import BedrockError
from app.core.logging import get_logger

logger = get_logger(__name__)

# Approximate pricing for Claude 3.5 Sonnet (us-east-1, on-demand)
_INPUT_COST_PER_TOKEN = 3.00 / 1_000_000   # $3.00 per 1M input tokens
_OUTPUT_COST_PER_TOKEN = 15.00 / 1_000_000  # $15.00 per 1M output tokens

# Retryable Bedrock error codes
_RETRYABLE_CODES = {
    "ThrottlingException",
    "ServiceUnavailableException",
    "RequestTimeout",
    "TooManyRequestsException",
}

_MAX_RETRIES = 3
_ANTHROPIC_VERSION = "bedrock-2023-05-31"

# JSON schema for invoice extraction — used as the tool input_schema
INVOICE_EXTRACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "vendor_name": {"type": ["string", "null"]},
        "vendor_address": {"type": ["string", "null"]},
        "vendor_tax_id": {"type": ["string", "null"]},
        "invoice_number": {"type": ["string", "null"]},
        "invoice_date": {
            "type": ["string", "null"],
            "description": "ISO 8601: YYYY-MM-DD",
        },
        "due_date": {"type": ["string", "null"], "description": "ISO 8601: YYYY-MM-DD"},
        "po_number": {"type": ["string", "null"]},
        "currency": {
            "type": ["string", "null"],
            "description": "ISO 4217 code e.g. USD, EUR",
        },
        "subtotal": {"type": ["number", "null"]},
        "tax_amount": {"type": ["number", "null"]},
        "total_amount": {"type": ["number", "null"]},
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "quantity": {"type": ["number", "null"]},
                    "unit_price": {"type": ["number", "null"]},
                    "amount": {"type": "number"},
                },
                "required": ["description", "amount"],
            },
        },
        "notes": {"type": ["string", "null"]},
        "extraction_confidence": {
            "type": "number",
            "description": "0.0–1.0 confidence in extraction quality",
        },
    },
    "required": [
        "vendor_name",
        "invoice_number",
        "total_amount",
        "line_items",
        "extraction_confidence",
    ],
}


@lru_cache(maxsize=1)
def _get_bedrock_runtime(endpoint_url: str | None, region: str):
    """Process-lifetime singleton Bedrock Runtime client."""
    kwargs: dict[str, Any] = {
        "region_name": region,
        "config": Config(retries={"max_attempts": 1, "mode": "standard"}),
    }
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("bedrock-runtime", **kwargs)


def _compute_cost(input_tokens: int, output_tokens: int) -> float:
    return round(
        input_tokens * _INPUT_COST_PER_TOKEN + output_tokens * _OUTPUT_COST_PER_TOKEN,
        6,
    )


def _is_retryable(exc: ClientError) -> bool:
    code = exc.response.get("Error", {}).get("Code", "")
    return code in _RETRYABLE_CODES


class BedrockClient:
    """
    Claude 3.5 Sonnet via Amazon Bedrock.
    Construct with explicit endpoint_url and region for testability.
    """

    def __init__(
        self,
        model_id: str,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
    ) -> None:
        self._model_id = model_id
        self._client = _get_bedrock_runtime(endpoint_url, region)

    def invoke_claude(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> str:
        """
        Plain text generation. Returns the text content of the first message.
        """
        body = {
            "anthropic_version": _ANTHROPIC_VERSION,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        response = self._invoke_with_retry(body)
        return response["content"][0]["text"]

    def invoke_with_tool(
        self,
        system_prompt: str,
        user_prompt: str,
        tool_name: str,
        tool_description: str,
        tool_schema: dict[str, Any],
        temperature: float = 0.0,
        max_tokens: int = 4096,
        prior_messages: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Structured output via Anthropic tool_use.
        Forces the model to return a JSON object matching tool_schema.

        Returns the parsed tool input dict.
        Raises BedrockError on API failure.
        """
        messages: list[dict[str, Any]] = prior_messages or []
        messages = messages + [{"role": "user", "content": user_prompt}]

        body = {
            "anthropic_version": _ANTHROPIC_VERSION,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt,
            "messages": messages,
            "tools": [
                {
                    "name": tool_name,
                    "description": tool_description,
                    "input_schema": tool_schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": tool_name},
        }

        response = self._invoke_with_retry(body)

        # Extract the tool_use block from the response
        for block in response.get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == tool_name:
                return block["input"]

        raise BedrockError(
            f"Model did not return a tool_use block for tool '{tool_name}'."
        )

    def _invoke_with_retry(self, body: dict[str, Any]) -> dict[str, Any]:
        """
        Invoke Bedrock with exponential backoff retry.
        ValidationException is not retried — it indicates a bad request.
        """
        last_exc: Exception | None = None

        for attempt in range(1, _MAX_RETRIES + 1):
            start = time.monotonic()
            try:
                response = self._client.invoke_model(
                    modelId=self._model_id,
                    body=json.dumps(body),
                    contentType="application/json",
                    accept="application/json",
                )
                latency_ms = round((time.monotonic() - start) * 1000, 2)
                parsed = json.loads(response["body"].read())

                usage = parsed.get("usage", {})
                input_tokens = usage.get("input_tokens", 0)
                output_tokens = usage.get("output_tokens", 0)
                cost_usd = _compute_cost(input_tokens, output_tokens)

                logger.info(
                    "bedrock_invoke_success",
                    model_id=self._model_id,
                    attempt=attempt,
                    latency_ms=latency_ms,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cost_usd=cost_usd,
                )
                return parsed

            except ClientError as exc:
                latency_ms = round((time.monotonic() - start) * 1000, 2)
                error_code = exc.response.get("Error", {}).get("Code", "")

                if error_code == "ValidationException":
                    logger.error(
                        "bedrock_validation_error",
                        model_id=self._model_id,
                        error=str(exc),
                    )
                    raise BedrockError(f"Bedrock validation error: {exc}") from exc

                logger.warning(
                    "bedrock_invoke_retryable_error",
                    model_id=self._model_id,
                    attempt=attempt,
                    error_code=error_code,
                    latency_ms=latency_ms,
                )
                last_exc = exc

                if attempt < _MAX_RETRIES:
                    time.sleep(2 ** (attempt - 1))  # 1s, 2s

            except Exception as exc:
                logger.error(
                    "bedrock_invoke_unexpected_error",
                    model_id=self._model_id,
                    attempt=attempt,
                    error=str(exc),
                )
                raise BedrockError(f"Unexpected Bedrock error: {exc}") from exc

        raise BedrockError(
            f"Bedrock invocation failed after {_MAX_RETRIES} attempts."
        ) from last_exc


def get_bedrock_client() -> BedrockClient:
    """Return the configured Bedrock client for the current environment."""
    from app.core.config import settings

    return BedrockClient(
        model_id=settings.bedrock_extraction_model_id,
        endpoint_url=settings.aws_endpoint_url,
        region=settings.aws_region,
    )
