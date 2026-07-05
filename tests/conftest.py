"""
Shared pytest fixtures for all test suites.

Unit tests mock AWS at the boto3 level (moto).
Integration tests use LocalStack.
Evaluation tests call real AWS services (Bedrock, Textract).
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Set test environment variables before any application imports
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("LOG_LEVEL", "WARNING")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "test")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("AWS_ENDPOINT_URL", "http://localhost:4566")
os.environ.setdefault("DYNAMODB_INVOICES_TABLE", "invoiceiq-invoices-test")
os.environ.setdefault("DYNAMODB_APPROVALS_TABLE", "invoiceiq-approvals-test")
os.environ.setdefault("DYNAMODB_VENDORS_TABLE", "invoiceiq-vendors-test")
os.environ.setdefault("DYNAMODB_POS_TABLE", "invoiceiq-pos-test")
os.environ.setdefault("DYNAMODB_EVENTS_TABLE", "invoiceiq-events-test")
os.environ.setdefault("S3_INVOICES_RAW_BUCKET", "invoiceiq-invoices-raw-test")
os.environ.setdefault("S3_INVOICES_PROCESSED_BUCKET", "invoiceiq-invoices-processed-test")
os.environ.setdefault(
    "SQS_INVOICE_PROCESSING_QUEUE_URL",
    "http://localhost:4566/000000000000/invoiceiq-invoice-processing-test",
)


@pytest.fixture(scope="session")
def app():
    """Create a single FastAPI app instance for the test session."""
    # Clear the settings LRU cache so test env vars are picked up
    from app.core.config import get_settings

    get_settings.cache_clear()

    from app.main import create_app

    return create_app()


@pytest.fixture
def client(app):
    """FastAPI TestClient — does not require a running server."""
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def client_raise(app):
    """TestClient that raises server exceptions (for asserting error handling)."""
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
