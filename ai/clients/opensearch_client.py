"""
OpenSearch Serverless client — wraps opensearch-py for InvoiceIQ.

All search methods inject a mandatory tenant_id filter so no cross-tenant
data leakage is possible, even if the caller forgets to filter.

Singleton via module-level factory; injectable in tests via constructor.

Authentication: SigV4 via requests-aws4auth (OpenSearch Serverless requires
request-level signing, not API keys).
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import boto3

from app.core.exceptions import OpenSearchError
from app.core.logging import get_logger

logger = get_logger(__name__)

# Index dimension for Titan Embeddings V2
_EMBEDDING_DIM = 1536

# Index mapping template for the vendor knowledge base
VENDOR_INDEX_MAPPING: dict[str, Any] = {
    "settings": {"index": {"knn": True}},
    "mappings": {
        "properties": {
            "tenant_id": {"type": "keyword"},
            "vendor_id": {"type": "keyword"},
            "name": {"type": "text", "analyzer": "standard"},
            "address": {"type": "text"},
            "tax_id": {"type": "keyword"},
            "is_active": {"type": "boolean"},
            "embedding": {
                "type": "knn_vector",
                "dimension": _EMBEDDING_DIM,
                "method": {
                    "name": "hnsw",
                    "space_type": "cosine",
                    "engine": "nmslib",
                },
            },
        }
    },
}


def _build_opensearch_client(endpoint: str, region: str):
    """
    Build an opensearch-py client with SigV4 auth for OpenSearch Serverless.
    Imported lazily to avoid hard dependency during test collection.
    """
    try:
        from opensearchpy import OpenSearch, RequestsHttpConnection, AWSV4SignerAsyncAuth
        from requests_aws4auth import AWS4Auth

        credentials = boto3.Session().get_credentials()
        awsauth = AWS4Auth(
            credentials.access_key,
            credentials.secret_key,
            region,
            "aoss",  # OpenSearch Serverless service name
            session_token=credentials.token,
        )
        return OpenSearch(
            hosts=[{"host": endpoint, "port": 443}],
            http_auth=awsauth,
            use_ssl=True,
            verify_certs=True,
            connection_class=RequestsHttpConnection,
            pool_maxsize=20,
        )
    except ImportError as exc:
        raise OpenSearchError(
            "opensearch-py and requests-aws4auth are required for OpenSearch operations. "
            "Install with: pip install opensearch-py requests-aws4auth"
        ) from exc


class OpenSearchClient:
    """
    Thin wrapper over opensearch-py for OpenSearch Serverless.

    Every search method injects a tenant_id term filter.
    Pass _client= in the constructor to override the real client with a mock.
    """

    def __init__(
        self,
        endpoint: str,
        region: str = "us-east-1",
        index: str = "invoiceiq-vectors",
        _client: Any = None,
    ) -> None:
        self._endpoint = endpoint
        self._region = region
        self._index = index
        # Allow test injection of a mock client
        self._client = _client or _build_opensearch_client(endpoint, region)

    # ── Index Operations ──────────────────────────────────────────────────────

    def ensure_index(self) -> None:
        """Create the vendor index if it does not exist."""
        try:
            if not self._client.indices.exists(index=self._index):
                self._client.indices.create(
                    index=self._index, body=VENDOR_INDEX_MAPPING
                )
                logger.info("opensearch_index_created", index=self._index)
        except Exception as exc:
            raise OpenSearchError(f"Failed to create index: {exc}") from exc

    def index_document(
        self,
        doc_id: str,
        document: dict[str, Any],
        tenant_id: str,
    ) -> None:
        """Index a document. Always stamps tenant_id on the document."""
        try:
            body = {**document, "tenant_id": tenant_id}
            self._client.index(
                index=self._index,
                id=doc_id,
                body=body,
                refresh="wait_for",
            )
            logger.info(
                "opensearch_document_indexed",
                index=self._index,
                doc_id=doc_id,
                tenant_id=tenant_id,
            )
        except Exception as exc:
            raise OpenSearchError(f"Failed to index document {doc_id}: {exc}") from exc

    def delete_document(self, doc_id: str) -> None:
        try:
            self._client.delete(index=self._index, id=doc_id, ignore=[404])
        except Exception as exc:
            raise OpenSearchError(f"Failed to delete document {doc_id}: {exc}") from exc

    # ── Search Operations ─────────────────────────────────────────────────────

    def search_knn(
        self,
        embedding: list[float],
        k: int,
        tenant_id: str,
        extra_filters: list[dict] | None = None,
    ) -> list[dict[str, Any]]:
        """
        k-NN vector search with mandatory tenant_id filter.
        Returns top-k hits with their _source and _score.
        """
        filters = [{"term": {"tenant_id": tenant_id}}]
        if extra_filters:
            filters.extend(extra_filters)

        body = {
            "size": k,
            "query": {
                "knn": {
                    "embedding": {
                        "vector": embedding,
                        "k": k,
                        "filter": {"bool": {"must": filters}},
                    }
                }
            },
        }
        return self._execute_search(body, tenant_id, "knn")

    def search_bm25(
        self,
        query: str,
        fields: list[str],
        tenant_id: str,
        size: int = 20,
        extra_filters: list[dict] | None = None,
    ) -> list[dict[str, Any]]:
        """
        BM25 full-text search with mandatory tenant_id filter.
        Returns top-size hits.
        """
        filters = [{"term": {"tenant_id": tenant_id}}]
        if extra_filters:
            filters.extend(extra_filters)

        body = {
            "size": size,
            "query": {
                "bool": {
                    "must": [{"multi_match": {"query": query, "fields": fields}}],
                    "filter": filters,
                }
            },
        }
        return self._execute_search(body, tenant_id, "bm25")

    def search_by_metadata(
        self,
        tenant_id: str,
        filters: list[dict],
        size: int = 10,
    ) -> list[dict[str, Any]]:
        """
        Metadata-only filter search. Useful for duplicate detection.
        Always includes tenant_id filter.
        """
        all_filters = [{"term": {"tenant_id": tenant_id}}, *filters]
        body = {
            "size": size,
            "query": {"bool": {"filter": all_filters}},
        }
        return self._execute_search(body, tenant_id, "metadata")

    def _execute_search(
        self,
        body: dict[str, Any],
        tenant_id: str,
        search_type: str,
    ) -> list[dict[str, Any]]:
        try:
            response = self._client.search(index=self._index, body=body)
            hits = response.get("hits", {}).get("hits", [])

            logger.info(
                "opensearch_search_complete",
                index=self._index,
                search_type=search_type,
                tenant_id=tenant_id,
                hit_count=len(hits),
            )
            return hits
        except Exception as exc:
            raise OpenSearchError(
                f"OpenSearch {search_type} search failed: {exc}"
            ) from exc


@lru_cache(maxsize=1)
def get_opensearch_client() -> OpenSearchClient:
    """Return the process-lifetime OpenSearch client."""
    from app.core.config import settings

    return OpenSearchClient(
        endpoint=settings.opensearch_endpoint,
        region=settings.aws_region,
        index=settings.opensearch_index,
    )
