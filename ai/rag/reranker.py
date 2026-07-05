"""
Cross-Encoder Re-Ranker — reduces top-20 candidates to top-5.

Uses Cohere Rerank via Amazon Bedrock when available.
Falls back to RRF score pass-through when Bedrock Cohere is not configured.

Design:
  - Accepts the top-20 hits from HybridRetriever
  - Sends (query, document_text) pairs to Cohere Rerank
  - Returns top-5 re-ranked results with relevance_score

The reranker is the last step before context assembly; it ensures only
the most relevant vendor context reaches the LLM extraction prompt.
"""

from __future__ import annotations

import json
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.exceptions import BedrockError
from app.core.logging import get_logger

logger = get_logger(__name__)

_COHERE_RERANK_MODEL = "cohere.rerank-english-v3"
_TOP_N = 5


def _build_document_text(hit: dict[str, Any]) -> str:
    """Convert an OpenSearch hit to a text string for reranking."""
    source = hit.get("_source", {})
    parts = [
        source.get("name", ""),
        source.get("address", ""),
        source.get("tax_id", ""),
    ]
    return " | ".join(p for p in parts if p)


class CrossEncoderReranker:
    """
    Cohere Rerank via Bedrock.
    Falls back to RRF score ordering when Bedrock is unavailable.
    Inject _bedrock_client= in tests to avoid real AWS calls.
    """

    def __init__(
        self,
        model_id: str = _COHERE_RERANK_MODEL,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
        _bedrock_client: Any = None,
    ) -> None:
        self._model_id = model_id
        if _bedrock_client is not None:
            self._client = _bedrock_client
        else:
            kwargs: dict[str, Any] = {
                "region_name": region,
                "config": Config(retries={"max_attempts": 2, "mode": "standard"}),
            }
            if endpoint_url:
                kwargs["endpoint_url"] = endpoint_url
            self._client = boto3.client("bedrock-runtime", **kwargs)

    def rerank(
        self,
        query: str,
        hits: list[dict[str, Any]],
        top_n: int = _TOP_N,
    ) -> list[dict[str, Any]]:
        """
        Re-rank hits using Cohere Rerank.
        Returns top_n results sorted by relevance_score descending.
        Falls back to input order on error.
        """
        if not hits:
            return []

        documents = [_build_document_text(h) for h in hits]

        try:
            body = json.dumps({
                "query": query,
                "documents": documents,
                "top_n": top_n,
                "api_version": 2,
            })
            response = self._client.invoke_model(
                modelId=self._model_id,
                body=body,
                contentType="application/json",
                accept="application/json",
            )
            result = json.loads(response["body"].read())
            reranked = result.get("results", [])

            output = []
            for item in reranked:
                original_idx = item["index"]
                hit = {
                    **hits[original_idx],
                    "_relevance_score": item["relevance_score"],
                }
                output.append(hit)

            logger.info(
                "reranker_complete",
                input_count=len(hits),
                output_count=len(output),
                top_n=top_n,
            )
            return output

        except (ClientError, KeyError, json.JSONDecodeError) as exc:
            logger.warning(
                "reranker_fallback",
                reason=str(exc),
                fallback="rrf_score_order",
            )
            # Fallback: return top_n in RRF score order
            return hits[:top_n]


def get_reranker() -> CrossEncoderReranker:
    from app.core.config import settings

    return CrossEncoderReranker(
        endpoint_url=settings.aws_endpoint_url,
        region=settings.aws_region,
    )
