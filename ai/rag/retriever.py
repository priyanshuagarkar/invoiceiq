"""
Hybrid Retriever — combines BM25 and k-NN search with Reciprocal Rank Fusion.

Pipeline:
  1. Run BM25 full-text search (top-20 by keyword relevance)
  2. Run k-NN vector search (top-20 by semantic similarity)
  3. Merge results with Reciprocal Rank Fusion (k=60 per RRF standard)
  4. Return top-20 merged and deduplicated results

Mandatory tenant_id filter is enforced by the OpenSearch client — this
retriever never queries without it.
"""

from __future__ import annotations

from typing import Any

from ai.clients.opensearch_client import OpenSearchClient, get_opensearch_client
from ai.rag.embedder import TitanEmbedder, get_embedder
from app.core.logging import get_logger

logger = get_logger(__name__)

_RRF_K = 60       # RRF constant; 60 is the standard recommendation
_TOP_K_EACH = 20  # Retrieve 20 from each search before merging
_TOP_K_FINAL = 20 # Return top-20 after merge


def _reciprocal_rank_fusion(
    bm25_hits: list[dict],
    knn_hits: list[dict],
) -> list[dict]:
    """
    Merge two ranked hit lists using Reciprocal Rank Fusion.
    Each list's documents are scored as 1 / (rank + k).
    Documents appearing in both lists accumulate scores.
    """
    scores: dict[str, float] = {}
    docs: dict[str, dict] = {}

    for rank, hit in enumerate(bm25_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0) + 1.0 / (rank + 1 + _RRF_K)
        docs[doc_id] = hit

    for rank, hit in enumerate(knn_hits):
        doc_id = hit["_id"]
        scores[doc_id] = scores.get(doc_id, 0) + 1.0 / (rank + 1 + _RRF_K)
        docs[doc_id] = hit

    sorted_ids = sorted(scores, key=lambda d: scores[d], reverse=True)
    return [
        {**docs[doc_id], "_rrf_score": scores[doc_id]}
        for doc_id in sorted_ids[:_TOP_K_FINAL]
    ]


class HybridRetriever:
    """
    Hybrid semantic + keyword retriever for vendor knowledge base.
    Inject clients in tests to avoid real AWS calls.
    """

    def __init__(
        self,
        opensearch_client: OpenSearchClient | None = None,
        embedder: TitanEmbedder | None = None,
    ) -> None:
        self._os = opensearch_client or get_opensearch_client()
        self._embedder = embedder or get_embedder()

    def retrieve_vendors(
        self,
        query: str,
        tenant_id: str,
        active_only: bool = True,
        k: int = _TOP_K_FINAL,
    ) -> list[dict[str, Any]]:
        """
        Retrieve top-k vendor records matching the query.
        Returns merged BM25 + k-NN results sorted by RRF score.
        """
        extra_filters: list[dict] = []
        if active_only:
            extra_filters.append({"term": {"is_active": True}})

        # BM25: keyword match on name and address
        bm25_hits = self._os.search_bm25(
            query=query,
            fields=["name^3", "address"],
            tenant_id=tenant_id,
            size=_TOP_K_EACH,
            extra_filters=extra_filters or None,
        )

        # k-NN: semantic match on embedding
        embedding = self._embedder.embed_text(query)
        knn_hits = self._os.search_knn(
            embedding=embedding,
            k=_TOP_K_EACH,
            tenant_id=tenant_id,
            extra_filters=extra_filters or None,
        )

        merged = _reciprocal_rank_fusion(bm25_hits, knn_hits)

        logger.info(
            "hybrid_retrieval_complete",
            tenant_id=tenant_id,
            query_length=len(query),
            bm25_hits=len(bm25_hits),
            knn_hits=len(knn_hits),
            merged_count=len(merged),
        )

        return merged[:k]


def get_retriever() -> HybridRetriever:
    """Return a HybridRetriever with the default clients."""
    return HybridRetriever()
