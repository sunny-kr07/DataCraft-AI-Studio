import ipaddress

import pytest
from fastapi.testclient import TestClient

from app import main
from app.storage import connect, consume_rate_limit, initialize


@pytest.fixture
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "rate-limit-app"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "metadata.sqlite3")
    with TestClient(main.app) as test_client:
        registered = test_client.post(
            "/api/v1/auth/register",
            json={
                "email": "rate-limit@example.test",
                "password": "a-secure-test-password",
            },
        )
        assert registered.status_code == 201
        yield test_client


def test_rate_limit_is_shared_across_database_connections_and_resets_by_window(
    tmp_path,
):
    database_path = tmp_path / "rate-limit.sqlite3"
    initialize(database_path)

    assert consume_rate_limit(database_path, "hashed-client", "general", 2, 60, 100) is None
    assert consume_rate_limit(database_path, "hashed-client", "general", 2, 60, 101) is None
    assert consume_rate_limit(database_path, "hashed-client", "general", 2, 60, 102) == 18
    assert consume_rate_limit(database_path, "hashed-client", "auth", 1, 60, 102) is None
    assert consume_rate_limit(database_path, "hashed-client", "general", 2, 60, 120) is None


def test_rate_limit_middleware_shares_counters_between_clients(client, monkeypatch):
    monkeypatch.setattr(main, "RATE_LIMIT_REQUESTS", 1)
    with connect(main.DATABASE_PATH) as connection:
        connection.execute("DELETE FROM rate_limit_buckets")

    first = client.get("/api/v1/health")
    with TestClient(main.app) as another_worker_client:
        second = another_worker_client.get("/api/v1/health")

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["retry-after"].isdigit()


def test_untrusted_forwarded_for_is_ignored(monkeypatch):
    monkeypatch.setattr(
        main,
        "TRUSTED_PROXY_NETWORKS",
        (
            ipaddress.ip_network("10.0.0.0/8"),
            ipaddress.ip_network("2001:db8::/32"),
        ),
    )

    assert (
        main._resolve_client_host("203.0.113.8", "198.51.100.9")
        == "203.0.113.8"
    )
    assert (
        main._resolve_client_host("10.0.0.4", "198.51.100.9, 10.0.0.3")
        == "198.51.100.9"
    )
    assert (
        main._resolve_client_host("10.0.0.4", "not-an-ip")
        == "10.0.0.4"
    )
    assert (
        main._resolve_client_host("2001:db8::4", "198.51.100.9")
        == "198.51.100.9"
    )


def test_untrusted_forwarded_proto_cannot_enable_hsts(client, monkeypatch):
    monkeypatch.setattr(
        main,
        "TRUSTED_PROXY_NETWORKS",
        (ipaddress.ip_network("10.0.0.0/8"),),
    )

    response = client.get(
        "/api/v1/health",
        headers={
            "X-Forwarded-For": "198.51.100.9",
            "X-Forwarded-Proto": "https",
        },
    )

    assert response.status_code == 200
    assert "strict-transport-security" not in response.headers
