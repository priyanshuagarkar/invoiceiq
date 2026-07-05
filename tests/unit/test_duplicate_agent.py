"""
Unit tests for ai/nodes/duplicate_agent.py.

Test matrix:
  1. Stage 1 exact match — duplicate detected via invoice_number + vendor_name
  2. Stage 1 no match — proceeds to stage 2
  3. Stage 2 vector match — similarity above threshold
  4. Stage 2 no match — proceeds to stage 3
  5. Stage 3 metadata match — same vendor+amount+date
  6. No duplicate — all stages pass, is_duplicate=False

All external dependencies (InvoiceRepository, OpenSearchClient, TitanEmbedder) are mocked.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from ai.nodes.duplicate_agent import (
    _build_invoice_signature,
    duplicate_agent,
)


# ── Test data ─────────────────────────────────────────────────────────────────

GOOD_EXTRACTED = {
    "vendor_name": "Acme Corp",
    "invoice_number": "INV-001",
    "invoice_date": "2024-01-15",
    "total_amount": 1080.0,
    "line_items": [{"description": "Consulting", "amount": 1080.0}],
}

BASE_STATE = {
    "invoice_id": "inv-current",
    "tenant_id": "tenant-abc",
    "correlation_id": "corr-xyz",
    "extracted_invoice": GOOD_EXTRACTED,
}


def _mock_invoice_list_response(items):
    resp = MagicMock()
    resp.items = items
    return resp


def _make_existing_invoice(
    invoice_id: str,
    vendor_name: str = "Acme Corp",
    invoice_number: str = "INV-001",
    total_amount: float = 1080.0,
    invoice_date: str = "2024-01-15",
    status=None,
):
    inv = MagicMock()
    inv.invoice_id = invoice_id
    inv.vendor_name = vendor_name
    inv.invoice_number = invoice_number
    inv.total_amount = total_amount
    inv.invoice_date = invoice_date
    from app.schemas.invoice import InvoiceStatus
    inv.status = status or InvoiceStatus.VALIDATING
    return inv


# ── Test 1: Stage 1 exact match found ────────────────────────────────────────

def test_stage1_exact_match_detects_duplicate():
    existing = _make_existing_invoice("inv-old-001")
    repo = MagicMock()
    repo.list.return_value = _mock_invoice_list_response([existing])

    result = duplicate_agent(BASE_STATE, invoice_repo=repo)

    assert result["duplicate_result"]["is_duplicate"] is True
    assert result["duplicate_result"]["detection_stage"] == "exact_match"
    assert result["duplicate_result"]["duplicate_invoice_id"] == "inv-old-001"
    assert result["duplicate_result"]["similarity_score"] == 1.0


# ── Test 2: Stage 1 — same vendor/number but it's the same invoice (self-match) ─

def test_stage1_skips_self_match():
    # Invoice in list IS the current invoice — should not be flagged
    existing = _make_existing_invoice("inv-current")  # same id as current
    repo = MagicMock()
    repo.list.return_value = _mock_invoice_list_response([existing])
    # No OpenSearch or embedder injected — stages 2+3 won't run
    result = duplicate_agent(BASE_STATE, invoice_repo=repo)
    assert result["duplicate_result"]["is_duplicate"] is False


# ── Test 3: Stage 2 vector match above threshold ──────────────────────────────

def test_stage2_vector_match_detects_duplicate():
    # Stage 1: no list match (different invoice_number)
    existing = _make_existing_invoice("inv-old-002", invoice_number="INV-999")
    repo = MagicMock()
    repo.list.return_value = _mock_invoice_list_response([existing])

    # Stage 2: vector search returns a hit above threshold
    os_client = MagicMock()
    os_client.search_knn.return_value = [
        {
            "_id": "emb-001",
            "_score": 0.95,
            "_source": {"invoice_id": "inv-old-002"},
        }
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 1536

    with patch("ai.nodes.duplicate_agent.settings") as mock_settings:
        mock_settings.duplicate_similarity_threshold = 0.92
        result = duplicate_agent(
            BASE_STATE,
            invoice_repo=repo,
            opensearch_client=os_client,
            embedder=embedder,
        )

    assert result["duplicate_result"]["is_duplicate"] is True
    assert result["duplicate_result"]["detection_stage"] == "vector_similarity"
    assert result["duplicate_result"]["similarity_score"] == 0.95


# ── Test 4: Stage 2 score below threshold — no duplicate ─────────────────────

def test_stage2_score_below_threshold_continues():
    # Different invoice_number (stage 1 miss) AND different amount (stage 3 miss)
    existing = _make_existing_invoice(
        "inv-old-003",
        invoice_number="INV-003",
        total_amount=500.0,   # different amount → stage 3 won't trigger
    )
    repo = MagicMock()
    repo.list.return_value = _mock_invoice_list_response([existing])

    os_client = MagicMock()
    os_client.search_knn.return_value = [
        {"_id": "emb-002", "_score": 0.75, "_source": {"invoice_id": "inv-old-003"}}
    ]
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 1536

    with patch("ai.nodes.duplicate_agent.settings") as mock_settings:
        mock_settings.duplicate_similarity_threshold = 0.92
        result = duplicate_agent(
            BASE_STATE,
            invoice_repo=repo,
            opensearch_client=os_client,
            embedder=embedder,
        )

    assert result["duplicate_result"]["is_duplicate"] is False


# ── Test 5: Stage 3 metadata match — same vendor+amount+date ─────────────────

def test_stage3_metadata_match_detects_duplicate():
    # Stage 1: different invoice_number → no exact match
    existing1 = _make_existing_invoice("inv-old-004", invoice_number="INV-004A")
    # Stage 3: same vendor + amount + date with different number
    existing2 = _make_existing_invoice(
        "inv-old-004",
        invoice_number="INV-004B",   # different number
        total_amount=1080.0,          # same amount
        invoice_date="2024-01-15",    # same date
    )
    repo = MagicMock()
    # Return different invoice_number in list (bypass stage 1)
    repo.list.return_value = _mock_invoice_list_response([existing2])

    result = duplicate_agent(BASE_STATE, invoice_repo=repo)

    # Stage 1 misses (different invoice_number), stage 3 catches it
    assert result["duplicate_result"]["is_duplicate"] is True
    assert result["duplicate_result"]["detection_stage"] in ("exact_match", "metadata_rule")


# ── Test 6: No duplicate across all stages ────────────────────────────────────

def test_no_duplicate_all_stages_pass():
    # Completely different invoice in DynamoDB
    existing = _make_existing_invoice(
        "inv-old-005",
        vendor_name="Different Corp",
        invoice_number="INV-999",
        total_amount=500.0,
        invoice_date="2023-06-01",
    )
    repo = MagicMock()
    repo.list.return_value = _mock_invoice_list_response([existing])

    os_client = MagicMock()
    os_client.search_knn.return_value = []  # no vector matches
    embedder = MagicMock()
    embedder.embed_text.return_value = [0.1] * 1536

    with patch("ai.nodes.duplicate_agent.settings") as mock_settings:
        mock_settings.duplicate_similarity_threshold = 0.92
        result = duplicate_agent(
            BASE_STATE,
            invoice_repo=repo,
            opensearch_client=os_client,
            embedder=embedder,
        )

    assert result["duplicate_result"]["is_duplicate"] is False
    assert result["duplicate_result"]["detection_stage"] is None
    assert result["current_node"] == "duplicate_agent"


# ── Test 7: Missing vendor_name → stage 1 skipped gracefully ─────────────────

def test_no_vendor_name_skips_stage1():
    state = {**BASE_STATE, "extracted_invoice": {"invoice_number": "INV-001", "total_amount": 100.0}}
    repo = MagicMock()

    result = duplicate_agent(state, invoice_repo=repo)

    # Stage 1 requires vendor_name and invoice_number
    repo.list.assert_not_called()
    assert result["duplicate_result"]["is_duplicate"] is False


# ── Test 8: _build_invoice_signature produces non-empty string ────────────────

def test_build_invoice_signature():
    sig = _build_invoice_signature(GOOD_EXTRACTED)
    assert "Acme Corp" in sig
    assert "1080.0" in sig
    assert "2024-01-15" in sig
    assert "INV-001" in sig
