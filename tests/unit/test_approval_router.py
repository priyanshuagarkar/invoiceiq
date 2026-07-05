"""
Unit tests for ai/nodes/approval_router_node.py.

Routing matrix (7 cases):
  1. Validation failed (failed_rules non-empty)        → EXCEPTION_QUEUE
  2. Duplicate detected (is_duplicate=True)            → REJECT
  3. Amount = 500 (boundary, ≤ auto_threshold)         → AUTO_APPROVE
  4. Amount = 500.01 (just above auto threshold)       → MANAGER_REVIEW
  5. Amount = 5000 (boundary, ≤ mgr_threshold)         → MANAGER_REVIEW
  6. Amount = 5000.01 (just above mgr_threshold)       → CFO_REVIEW
  7. Amount is None (not extracted)                    → EXCEPTION_QUEUE
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from ai.nodes.approval_router_node import (
    AUTO_APPROVE,
    CFO_REVIEW,
    EXCEPTION_QUEUE,
    MANAGER_REVIEW,
    REJECT,
    approval_router_node,
)


def _make_state(
    total_amount=None,
    failed_rules=None,
    is_duplicate=False,
) -> dict:
    extracted = {}
    if total_amount is not None:
        extracted["total_amount"] = total_amount
    return {
        "invoice_id": "inv-001",
        "tenant_id": "tenant-abc",
        "extracted_invoice": extracted,
        "failed_rules": failed_rules or [],
        "duplicate_result": {
            "is_duplicate": is_duplicate,
            "duplicate_invoice_id": "inv-old-001" if is_duplicate else None,
            "detection_stage": "exact_match" if is_duplicate else None,
            "similarity_score": 1.0 if is_duplicate else None,
        },
    }


def _settings_mock(auto=500.0, mgr=5000.0):
    mock = MagicMock()
    mock.approval_auto_threshold = auto
    mock.approval_manager_threshold = mgr
    return mock


# ── Test 1: Validation failed → EXCEPTION_QUEUE ──────────────────────────────

def test_validation_failed_routes_to_exception_queue():
    state = _make_state(total_amount=100.0, failed_rules=["VENDOR_NAME_MISSING"])
    with patch("ai.nodes.approval_router_node.settings", _settings_mock()):
        result = approval_router_node(state)
    assert result["approval_decision"] == EXCEPTION_QUEUE
    assert "Validation failed" in result["routing_reason"]


# ── Test 2: Duplicate detected → REJECT ──────────────────────────────────────

def test_duplicate_detected_routes_to_reject():
    state = _make_state(total_amount=1000.0, is_duplicate=True)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock()):
        result = approval_router_node(state)
    assert result["approval_decision"] == REJECT
    assert "Duplicate" in result["routing_reason"]


# ── Test 3: Amount = 500 (at boundary) → AUTO_APPROVE ────────────────────────

def test_amount_at_auto_threshold_is_auto_approved():
    state = _make_state(total_amount=500.0)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock(auto=500.0)):
        result = approval_router_node(state)
    assert result["approval_decision"] == AUTO_APPROVE


# ── Test 4: Amount = 500.01 → MANAGER_REVIEW ─────────────────────────────────

def test_amount_just_above_auto_threshold_is_manager_review():
    state = _make_state(total_amount=500.01)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock(auto=500.0, mgr=5000.0)):
        result = approval_router_node(state)
    assert result["approval_decision"] == MANAGER_REVIEW


# ── Test 5: Amount = 5000 (at boundary) → MANAGER_REVIEW ─────────────────────

def test_amount_at_manager_threshold_is_manager_review():
    state = _make_state(total_amount=5000.0)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock(auto=500.0, mgr=5000.0)):
        result = approval_router_node(state)
    assert result["approval_decision"] == MANAGER_REVIEW


# ── Test 6: Amount = 5000.01 → CFO_REVIEW ────────────────────────────────────

def test_amount_just_above_manager_threshold_is_cfo_review():
    state = _make_state(total_amount=5000.01)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock(auto=500.0, mgr=5000.0)):
        result = approval_router_node(state)
    assert result["approval_decision"] == CFO_REVIEW


# ── Test 7: Amount = None → EXCEPTION_QUEUE ──────────────────────────────────

def test_missing_amount_routes_to_exception_queue():
    state = _make_state(total_amount=None)
    with patch("ai.nodes.approval_router_node.settings", _settings_mock()):
        result = approval_router_node(state)
    assert result["approval_decision"] == EXCEPTION_QUEUE
    assert "Total amount" in result["routing_reason"]


# ── Validation failures take priority over duplicates ─────────────────────────

def test_validation_failure_takes_priority_over_duplicate():
    state = _make_state(
        total_amount=1000.0,
        failed_rules=["VENDOR_NAME_MISSING"],
        is_duplicate=True,  # both triggered — validation wins
    )
    with patch("ai.nodes.approval_router_node.settings", _settings_mock()):
        result = approval_router_node(state)
    assert result["approval_decision"] == EXCEPTION_QUEUE


# ── Invoice repo update called for AUTO_APPROVE ───────────────────────────────

def test_invoice_repo_updated_on_auto_approve():
    state = _make_state(total_amount=100.0)
    repo = MagicMock()
    with patch("ai.nodes.approval_router_node.settings", _settings_mock()):
        approval_router_node(state, invoice_repo=repo)
    repo.update_status.assert_called_once()
    call_args = repo.update_status.call_args
    from app.schemas.invoice import InvoiceStatus
    assert call_args[0][2] == InvoiceStatus.APPROVED
