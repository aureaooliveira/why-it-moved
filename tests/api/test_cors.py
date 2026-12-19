from collections.abc import Callable

from fastapi.testclient import TestClient


def test_default_origin_allowed(client: TestClient) -> None:
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_other_origin_rejected(client: TestClient) -> None:
    r = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_configured_origin(client_with_origins: Callable[..., TestClient]) -> None:
    c = client_with_origins("https://dash.example")
    ok = c.get("/api/health", headers={"Origin": "https://dash.example"})
    assert ok.headers["access-control-allow-origin"] == "https://dash.example"
    default = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert "access-control-allow-origin" not in default.headers
