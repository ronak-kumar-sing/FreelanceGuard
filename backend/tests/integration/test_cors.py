"""Integration tests for FreelanceGuard CORS middleware."""

from fastapi.testclient import TestClient


def test_cors_preflight_allowed(client: TestClient) -> None:
    """Preflight OPTIONS from allowed origin echoes origin and allows headers."""
    response = client.options(
        "/deals",
        headers={
            "Origin": "http://localhost:8081",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-User-Id",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:8081"
    assert "x-user-id" in response.headers.get("access-control-allow-headers", "").lower()


def test_cors_preflight_disallowed(client: TestClient) -> None:
    """Preflight OPTIONS from untrusted origin does not return allow-origin header."""
    response = client.options(
        "/deals",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-User-Id",
        },
    )
    assert "access-control-allow-origin" not in response.headers
