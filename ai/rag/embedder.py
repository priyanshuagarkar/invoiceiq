"""
Titan Embeddings V2 — wraps Bedrock for text→vector encoding.

Features:
  - Single text embedding: embed_text()
  - Batch embedding: embed_batch() (sequential; Bedrock has no native batch API)
  - LRU cache: caches the last 100 embeddings by text hash to avoid
    re-embedding the same vendor name or field on every invoice

Dimension: 1536 (Titan Embeddings V2 default)
"""

from __future__ import annotations

import json
from functools import lru_cache
from hashlib import sha256
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.exceptions import BedrockError
from app.core.logging import get_logger

logger = get_logger(__name__)

_TITAN_MODEL_ID = "amazon.titan-embed-text-v2:0"
_EMBEDDING_DIM = 1536
_CACHE_SIZE = 100


@lru_cache(maxsize=1)
def _get_bedrock_runtime(endpoint_url: str | None, region: str):
    kwargs: dict[str, Any] = {
        "region_name": region,
        "config": Config(retries={"max_attempts": 3, "mode": "standard"}),
    }
    if endpoint_url:
        kwargs["endpoint_url"] = endpoint_url
    return boto3.client("bedrock-runtime", **kwargs)


def _text_hash(text: str) -> str:
    return sha256(text.encode()).hexdigest()


class TitanEmbedder:
    """
    Bedrock Titan Embeddings V2 client.
    Inject _bedrock_client= in tests to avoid real AWS calls.
    """

    def __init__(
        self,
        model_id: str = _TITAN_MODEL_ID,
        endpoint_url: str | None = None,
        region: str = "us-east-1",
        _bedrock_client: Any = None,
    ) -> None:
        self._model_id = model_id
        self._client = _bedrock_client or _get_bedrock_runtime(endpoint_url, region)
        self._cache: dict[str, list[float]] = {}

    def embed_text(self, text: str) -> list[float]:
        """
        Embed a single text string.
        Returns cached result if available (keyed on SHA-256 of text).
        """
        if not text or not text.strip():
            return [0.0] * _EMBEDDING_DIM

        key = _text_hash(text.strip())
        if key in self._cache:
            return self._cache[key]

        embedding = self._invoke_titan(text.strip())

        # Bounded LRU: evict oldest if at capacity
        if len(self._cache) >= _CACHE_SIZE:
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        self._cache[key] = embedding
        return embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """
        Embed multiple texts sequentially (Bedrock has no batch API).
        Cache hits are served without network calls.
        """
        return [self.embed_text(t) for t in texts]

    def _invoke_titan(self, text: str) -> list[float]:
        try:
            body = json.dumps({"inputText": text, "dimensions": _EMBEDDING_DIM})
            response = self._client.invoke_model(
                modelId=self._model_id,
                body=body,
                contentType="application/json",
                accept="application/json",
            )
            result = json.loads(response["body"].read())
            embedding = result["embedding"]

            logger.info(
                "titan_embed_success",
                model_id=self._model_id,
                input_token_count=result.get("inputTextTokenCount", 0),
                dim=len(embedding),
            )
            return embedding
        except ClientError as exc:
            raise BedrockError(f"Titan embedding failed: {exc}") from exc
        except Exception as exc:
            raise BedrockError(f"Unexpected embedding error: {exc}") from exc


@lru_cache(maxsize=1)
def get_embedder() -> TitanEmbedder:
    """Return the process-lifetime embedder instance."""
    from app.core.config import settings

    return TitanEmbedder(
        model_id=settings.bedrock_embedding_model_id,
        endpoint_url=settings.aws_endpoint_url,
        region=settings.aws_region,
    )
