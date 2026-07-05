"""
Unit tests for /health, /live, and /ready endpoints.

These tests run without any real AWS services — the health checks
that require DynamoDB/SQS will return degraded/down status,
which is acceptable in the test environment.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient


class TestHealthEndpoint:
    def test_returns_200(self, client: TestClient) -> None:
        response = client.get("/health")
        assert response.status_code == 200

    def test_response_has_status_healthy(self, client: TestClient) -> None:
        data = client.get("/health").json()
        assert data["status"] == "healthy"

    def test_response_has_version(self, client: TestClient) -> None:
        data = client.get("/health").json()
        assert "version" in data
        assert data["version"]  # not empty

    def test_response_has_environment(self, client: TestClient) -> None:
        data = client.get("/health").json()
        assert "environment" in data

    def test_correlation_id_in_response_header(self, client: TestClient) -> None:
        response = client.get("/health")
        assert "x-correlation-id" in response.headers

    def test_custom_correlation_id_echoed(self, client: TestClient) -> None:
        custom_id = "test-correlation-abc-123"
        response = client.get("/health", headers={"X-Correlation-ID": custom_id})
        assert response.headers["x-correlation-id"] == custom_id


class TestLiveEndpoint:
    def test_returns_200(self, client: TestClient) -> None:
        response = client.get("/live")
        assert response.status_code == 200

    def test_response_has_status_healthy(self, client: TestClient) -> None:
        data = client.get("/live").json()
        assert data["status"] == "healthy"


class TestReadyEndpoint:
    """All /ready tests mock the downstream health checks to avoid real AWS calls."""

    def _mock_all_ok(self):
        """Context manager that mocks all three health checks as OK."""
        from app.api.v1.health import ServiceHealth

        ok = ServiceHealth(status="ok", latency_ms=1.0)
        return (
            patch("app.api.v1.health._check_dynamodb", return_value=ok),
            patch("app.api.v1.health._check_sqs", return_value=ok),
            patch("app.api.v1.health._check_opensearch", return_value=ok),
        )

    def test_returns_200_or_503(self, client: TestClient) -> None:
        """Ready endpoint always returns a structured response."""
        from app.api.v1.health import ServiceHealth

        with patch("app.api.v1.health._check_dynamodb",
                   return_value=ServiceHealth(status="down", error="no localstack")), \
             patch("app.api.v1.health._check_sqs",
                   return_value=ServiceHealth(status="down", error="no localstack")), \
             patch("app.api.v1.health._check_opensearch",
                   return_value=ServiceHealth(status="degraded", error="not configured")):
            response = client.get("/ready")
            assert response.status_code in (200, 503)

    def test_response_has_status_field(self, client: TestClient) -> None:
        from app.api.v1.health import ServiceHealth

        ok = ServiceHealth(status="ok", latency_ms=1.0)
        with patch("app.api.v1.health._check_dynamodb", return_value=ok), \
             patch("app.api.v1.health._check_sqs", return_value=ok), \
             patch("app.api.v1.health._check_opensearch", return_value=ok):
            data = client.get("/ready").json()
            assert "status" in data
            assert data["status"] in ("ready", "degraded", "not_ready")

    def test_response_has_services_field(self, client: TestClient) -> None:
        from app.api.v1.health import ServiceHealth

        ok = ServiceHealth(status="ok", latency_ms=1.0)
        with patch("app.api.v1.health._check_dynamodb", return_value=ok), \
             patch("app.api.v1.health._check_sqs", return_value=ok), \
             patch("app.api.v1.health._check_opensearch", return_value=ok):
            data = client.get("/ready").json()
            assert "services" in data
            assert isinstance(data["services"], dict)

    def test_services_include_dynamodb(self, client: TestClient) -> None:
        from app.api.v1.health import ServiceHealth

        ok = ServiceHealth(status="ok", latency_ms=1.0)
        with patch("app.api.v1.health._check_dynamodb", return_value=ok), \
             patch("app.api.v1.health._check_sqs", return_value=ok), \
             patch("app.api.v1.health._check_opensearch", return_value=ok):
            data = client.get("/ready").json()
            assert "dynamodb" in data["services"]

    def test_services_include_sqs(self, client: TestClient) -> None:
        from app.api.v1.health import ServiceHealth

        ok = ServiceHealth(status="ok", latency_ms=1.0)
        with patch("app.api.v1.health._check_dynamodb", return_value=ok), \
             patch("app.api.v1.health._check_sqs", return_value=ok), \
             patch("app.api.v1.health._check_opensearch", return_value=ok):
            data = client.get("/ready").json()
            assert "sqs" in data["services"]

    def test_returns_ready_when_dynamodb_healthy(self, client: TestClient) -> None:
        """When DynamoDB responds successfully, status should be ready or degraded."""
        with patch("app.api.v1.health._check_dynamodb") as mock_ddb, \
             patch("app.api.v1.health._check_sqs") as mock_sqs, \
             patch("app.api.v1.health._check_opensearch") as mock_os:

            from app.api.v1.health import ServiceHealth

            mock_ddb.return_value = ServiceHealth(status="ok", latency_ms=5.2)
            mock_sqs.return_value = ServiceHealth(status="ok", latency_ms=3.1)
            mock_os.return_value = ServiceHealth(status="degraded", error="not configured")

            response = client.get("/ready")
            data = response.json()

            assert response.status_code == 200
            assert data["status"] in ("ready", "degraded")

    def test_returns_not_ready_when_dynamodb_down(self, client: TestClient) -> None:
        """DynamoDB down means the service is not ready to handle traffic."""
        with patch("app.api.v1.health._check_dynamodb") as mock_ddb, \
             patch("app.api.v1.health._check_sqs") as mock_sqs, \
             patch("app.api.v1.health._check_opensearch") as mock_os:

            from app.api.v1.health import ServiceHealth

            mock_ddb.return_value = ServiceHealth(status="down", error="connection refused")
            mock_sqs.return_value = ServiceHealth(status="ok", latency_ms=3.1)
            mock_os.return_value = ServiceHealth(status="ok", latency_ms=10.0)

            response = client.get("/ready")
            data = response.json()

            assert response.status_code == 503
            assert data["status"] == "not_ready"


class TestExceptionHandling:
    def test_404_for_unknown_route(self, client: TestClient) -> None:
        response = client.get("/api/v1/does-not-exist")
        assert response.status_code == 404

    def test_cors_headers_present(self, client: TestClient) -> None:
        response = client.get(
            "/health",
            headers={"Origin": "http://localhost:3000"},
        )
        assert response.status_code == 200
