"""Authentication, session-lifecycle, and cross-user ownership tests.

These complement the basic auth tests in ``test_api.py``. The central safety
property: a signed-in user can only reach datasets (and everything scoped to a
dataset: versions, sessions, history, exports, deletion) that they own.
"""

import io
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import main
from app.storage import connect, initialize, insert_dataset, iso_now

PASSWORD = "a-secure-test-password"
CSV = b"region,revenue\nWest,10\nEast,20\n"
BACKEND_DIR = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Helpers and fixtures
# ---------------------------------------------------------------------------


def _patch_storage(monkeypatch, tmp_path):
    data_dir = tmp_path / "insightai"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "insightai.sqlite3")


def _sign_up(test_client, email, password=PASSWORD):
    """Register ``email`` on ``test_client`` and arm its CSRF header."""
    response = test_client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert response.status_code == 201, response.text
    test_client.headers["X-CSRF-Token"] = test_client.cookies.get("insightai_csrf")
    return response


def _upload(test_client, name="data.csv", content=CSV):
    response = test_client.post(
        "/api/v1/datasets",
        files={"file": (name, io.BytesIO(content), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _insert_legacy_dataset(dataset_id="legacy-dataset", owner_id=None):
    insert_dataset(
        main.DATABASE_PATH,
        {
            "id": dataset_id,
            "owner_id": owner_id,
            "name": "Legacy data",
            "original_filename": "legacy.csv",
            "file_type": "csv",
            "storage_filename": f"{dataset_id}.csv",
            "size_bytes": 10,
            "row_count": 1,
            "column_count": 1,
            "schema": [],
            "original_fingerprint": "fingerprint",
            "created_at": iso_now(),
            "version_id": f"{dataset_id}-version",
        },
    )


@pytest.fixture
def app_client(tmp_path, monkeypatch):
    """An *unauthenticated* client on a fresh database."""
    _patch_storage(monkeypatch, tmp_path)
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def signed_in(app_client):
    _sign_up(app_client, "analyst@example.test")
    return app_client


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Two signed-in users on one app; ``owner`` has uploaded one dataset.

    Module-scoped so the exhaustive per-route checks stay fast. Tests that
    mutate state must create their own datasets rather than reuse this one.
    """
    patcher = pytest.MonkeyPatch()
    _patch_storage(patcher, tmp_path_factory.mktemp("auth-world"))
    patcher.setattr(main, "RATE_LIMIT_REQUESTS", 100_000)
    with TestClient(main.app) as owner, TestClient(main.app) as other:
        _sign_up(owner, "owner@example.test")
        _sign_up(other, "other@example.test")
        yield SimpleNamespace(
            owner=owner, other=other, dataset_id=_upload(owner, "private.csv")
        )
    patcher.undo()


# ---------------------------------------------------------------------------
# Route coverage: nothing can silently bypass the ownership check
# ---------------------------------------------------------------------------

PUBLIC_OR_ACCOUNT_ROUTES = {
    ("GET", "/api/v1/health"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/datasets"),  # creates a dataset owned by the caller
    ("GET", "/api/v1/datasets"),  # filtered to the caller's datasets
}


def _api_routes():
    for route in main.app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/v1"):
            for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
                yield method, route.path


DATASET_SCOPED_ROUTES = [
    (method, path)
    for method, path in _api_routes()
    if "{dataset_id}" in path
]


def _fill(path, dataset_id):
    return path.format(
        dataset_id=dataset_id,
        session_id="no-such-session",
        analysis_id="no-such-analysis",
        operation_id="no-such-operation",
    )


def _call(test_client, method, url):
    if method in {"POST", "PUT", "PATCH", "DELETE"}:
        return test_client.request(method, url, json={})
    return test_client.request(method, url)


def test_every_route_is_public_account_level_or_dataset_scoped():
    """A new route that is not dataset-scoped must be reviewed on purpose."""
    unclassified = [
        (method, path)
        for method, path in _api_routes()
        if (method, path) not in PUBLIC_OR_ACCOUNT_ROUTES
        and "{dataset_id}" not in path
    ]
    assert unclassified == [], (
        "Routes outside /datasets/{dataset_id}/... skip the ownership "
        f"middleware; classify or protect them: {unclassified}"
    )
    assert len(DATASET_SCOPED_ROUTES) >= 25  # guards against an empty parametrize


@pytest.mark.parametrize(("method", "path"), DATASET_SCOPED_ROUTES)
def test_dataset_route_returns_404_to_a_non_owner(world, method, path):
    response = _call(world.other, method, _fill(path, world.dataset_id))

    assert response.status_code == 404, (method, path, response.text)
    error = response.json()["error"]
    assert error["code"] == "NOT_FOUND"
    assert error["message"] == "Dataset not found."
    assert response.headers["x-request-id"] == error["request_id"]


@pytest.mark.parametrize(("method", "path"), DATASET_SCOPED_ROUTES)
def test_dataset_route_requires_a_session(world, method, path):
    with TestClient(main.app) as anonymous:  # no cookies at all
        response = _call(anonymous, method, _fill(path, world.dataset_id))

    assert response.status_code == 401, (method, path, response.text)
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        route
        for route in DATASET_SCOPED_ROUTES
        if route != ("DELETE", "/api/v1/datasets/{dataset_id}")  # destructive
    ],
)
def test_dataset_route_is_reachable_by_the_owner(world, method, path):
    """Sanity check so the 404 tests above are not passing vacuously."""
    response = _call(world.owner, method, _fill(path, world.dataset_id))

    assert response.status_code not in {401, 403}, (method, path, response.text)
    if response.status_code == 404:
        # Handler-level 404s (e.g. unknown session id) are fine; the
        # middleware's "dataset not found" is not.
        assert response.json()["error"]["message"] != "Dataset not found."


def test_non_owner_cannot_delete_and_owner_data_survives(world):
    denied = world.other.delete(f"/api/v1/datasets/{world.dataset_id}")

    assert denied.status_code == 404
    assert world.owner.get(f"/api/v1/datasets/{world.dataset_id}").status_code == 200
    assert world.other.get("/api/v1/datasets").json() == {"datasets": []}
    assert [d["id"] for d in world.owner.get("/api/v1/datasets").json()["datasets"]] == [
        world.dataset_id
    ]


@pytest.mark.parametrize(
    "url_template",
    [
        "/api/v1/datasets/{id}/",  # trailing slash
        "/api/v1/datasets/{id}/preview/",
        "/api/v1/datasets//{id}",  # doubled slash
        "/api/v1/datasets/%{hex}{rest}",  # percent-encoded first character
    ],
)
def test_path_variations_do_not_bypass_the_owner_check(world, url_template):
    first, rest = world.dataset_id[0], world.dataset_id[1:]
    url = url_template.format(
        id=world.dataset_id, hex=format(ord(first), "02X"), rest=rest
    )

    response = world.other.get(url)

    assert response.status_code in {404, 405}, (url, response.status_code)
    assert "private.csv" not in response.text
    assert "region" not in response.text


# ---------------------------------------------------------------------------
# Dataset-scoped child resources (sessions, history) with real identifiers
# ---------------------------------------------------------------------------


def test_analyst_sessions_and_history_are_isolated_by_owner_and_dataset(
    tmp_path, monkeypatch
):
    _patch_storage(monkeypatch, tmp_path)
    with TestClient(main.app) as owner, TestClient(main.app) as other:
        _sign_up(owner, "owner@example.test")
        _sign_up(other, "other@example.test")
        first = _upload(owner, "first.csv")
        second = _upload(owner, "second.csv")

        session = owner.post(
            f"/api/v1/datasets/{first}/analyst/sessions", json={"title": "Private"}
        )
        assert session.status_code == 201
        session_id = session.json()["id"]
        analysis = owner.post(
            f"/api/v1/datasets/{first}/analyst",
            json={
                "question": "How many rows are there?",
                "provider_data_consent": False,
                "mode": "auto",
                "save_history": True,
            },
        )
        assert analysis.status_code == 200
        analysis_id = analysis.json()["analysis_id"]

        # Another user: every real identifier still 404s.
        for url in (
            f"/api/v1/datasets/{first}/analyst/sessions",
            f"/api/v1/datasets/{first}/analyst/sessions/{session_id}",
            f"/api/v1/datasets/{first}/analyst/history",
            f"/api/v1/datasets/{first}/analyst/history/{analysis_id}",
        ):
            assert other.get(url).status_code == 404, url
        assert (
            other.post(
                f"/api/v1/datasets/{first}/analyst/sessions", json={"title": "Sneaky"}
            ).status_code
            == 404
        )
        assert (
            other.post(
                f"/api/v1/datasets/{first}/analyst",
                json={
                    "question": "How many rows are there?",
                    "provider_data_consent": False,
                    "mode": "auto",
                    "save_history": True,
                },
            ).status_code
            == 404
        )

        # The owner's *other* dataset cannot reach the first dataset's items.
        assert (
            owner.get(
                f"/api/v1/datasets/{second}/analyst/sessions/{session_id}"
            ).status_code
            == 404
        )
        assert (
            owner.get(
                f"/api/v1/datasets/{second}/analyst/history/{analysis_id}"
            ).status_code
            == 404
        )
        # ...and nothing the intruder tried was persisted on the owner's dataset.
        sessions = owner.get(f"/api/v1/datasets/{first}/analyst/sessions").json()
        assert [item["title"] for item in sessions["sessions"]] == ["Private"]
        history = owner.get(f"/api/v1/datasets/{first}/analyst/history").json()
        assert [item["id"] for item in history["analyses"]] == [analysis_id]


def test_each_user_sees_only_their_own_datasets(tmp_path, monkeypatch):
    _patch_storage(monkeypatch, tmp_path)
    with TestClient(main.app) as alice, TestClient(main.app) as bob:
        _sign_up(alice, "alice@example.test")
        _sign_up(bob, "bob@example.test")
        alice_id = _upload(alice, "same-name.csv")
        bob_id = _upload(bob, "same-name.csv")

        assert alice_id != bob_id
        assert [d["id"] for d in alice.get("/api/v1/datasets").json()["datasets"]] == [alice_id]
        assert [d["id"] for d in bob.get("/api/v1/datasets").json()["datasets"]] == [bob_id]
        assert alice.get(f"/api/v1/datasets/{bob_id}").status_code == 404
        assert bob.get(f"/api/v1/datasets/{alice_id}/export.csv").status_code == 404

        # Owner deletion works and does not touch the other user's data.
        assert alice.delete(f"/api/v1/datasets/{alice_id}").status_code == 200
        assert bob.get(f"/api/v1/datasets/{bob_id}").status_code == 200


# ---------------------------------------------------------------------------
# Legacy / unowned data
# ---------------------------------------------------------------------------


def _ids(test_client):
    return [d["id"] for d in test_client.get("/api/v1/datasets").json()["datasets"]]


def test_by_default_nobody_auto_claims_unowned_datasets(app_client):
    """Open registration must never hand pre-auth data to a random visitor."""
    assert main.LEGACY_OWNER_EMAIL == ""
    _insert_legacy_dataset("legacy-dataset")

    _sign_up(app_client, "first@example.test")
    assert _ids(app_client) == []
    assert app_client.get("/api/v1/datasets/legacy-dataset").status_code == 404

    with TestClient(main.app) as second:
        _sign_up(second, "second@example.test")
        assert _ids(second) == []
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        owner = connection.execute(
            "SELECT owner_id FROM datasets WHERE id = 'legacy-dataset'"
        ).fetchone()[0]
    assert owner is None  # still unowned, available for a deliberate claim


def test_only_the_designated_email_claims_unowned_datasets_on_registration(
    app_client, monkeypatch
):
    monkeypatch.setattr(main, "LEGACY_OWNER_EMAIL", "keeper@example.test")
    _insert_legacy_dataset("legacy-dataset")

    # A stranger registering first gets nothing, even though they were first.
    with TestClient(main.app) as stranger:
        _sign_up(stranger, "stranger@example.test")
        assert _ids(stranger) == []
        assert stranger.get("/api/v1/datasets/legacy-dataset").status_code == 404

    _sign_up(app_client, "  Keeper@Example.Test ")  # case/whitespace-insensitive
    assert _ids(app_client) == ["legacy-dataset"]
    assert app_client.get("/api/v1/datasets/legacy-dataset").status_code == 200


def test_designated_account_that_registered_earlier_claims_on_next_login(
    app_client, monkeypatch
):
    _sign_up(app_client, "keeper@example.test")  # registered before it was configured
    _insert_legacy_dataset("legacy-dataset")
    assert _ids(app_client) == []

    monkeypatch.setattr(main, "LEGACY_OWNER_EMAIL", "keeper@example.test")
    with TestClient(main.app) as device:
        login = device.post(
            "/api/v1/auth/login",
            json={"email": "keeper@example.test", "password": PASSWORD},
        )
        assert login.status_code == 200
        assert _ids(device) == ["legacy-dataset"]


def test_failed_or_non_designated_login_does_not_claim(app_client, monkeypatch):
    _sign_up(app_client, "someone@example.test")
    _insert_legacy_dataset("legacy-dataset")
    monkeypatch.setattr(main, "LEGACY_OWNER_EMAIL", "keeper@example.test")
    with TestClient(main.app) as keeper:
        _sign_up(keeper, "keeper@example.test", "keeper-secure-password")
    # re-seed an orphan, since registering the keeper already claimed the first
    _insert_legacy_dataset("second-legacy")

    with TestClient(main.app) as attacker:
        wrong = attacker.post(
            "/api/v1/auth/login",
            json={"email": "keeper@example.test", "password": "not-the-password"},
        )
        assert wrong.status_code == 401
    with TestClient(main.app) as other_user:
        ok = other_user.post(
            "/api/v1/auth/login",
            json={"email": "someone@example.test", "password": PASSWORD},
        )
        assert ok.status_code == 200
        assert _ids(other_user) == []
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        owner = connection.execute(
            "SELECT owner_id FROM datasets WHERE id = 'second-legacy'"
        ).fetchone()[0]
    assert owner is None


def test_claimed_datasets_are_not_reassigned_to_other_users(app_client, monkeypatch):
    monkeypatch.setattr(main, "LEGACY_OWNER_EMAIL", "keeper@example.test")
    _insert_legacy_dataset("legacy-dataset")
    _sign_up(app_client, "keeper@example.test")

    with TestClient(main.app) as later:
        _sign_up(later, "later@example.test")
        assert _ids(later) == []
        assert later.get("/api/v1/datasets/legacy-dataset").status_code == 404
    assert _ids(app_client) == ["legacy-dataset"]


def test_orphaned_dataset_is_hidden_from_users_who_registered_before_it_existed(
    signed_in,
):
    _insert_legacy_dataset("orphan", owner_id=None)

    assert signed_in.get("/api/v1/datasets").json() == {"datasets": []}
    assert signed_in.get("/api/v1/datasets/orphan").status_code == 404
    assert signed_in.delete("/api/v1/datasets/orphan").status_code == 404


def test_initialize_adds_owner_column_to_a_pre_auth_database_and_keeps_rows(
    tmp_path,
):
    database_path = tmp_path / "pre-auth.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE datasets (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                file_type TEXT NOT NULL CHECK(file_type IN ('csv', 'xlsx')),
                storage_filename TEXT NOT NULL UNIQUE,
                size_bytes INTEGER NOT NULL,
                row_count INTEGER NOT NULL,
                column_count INTEGER NOT NULL,
                schema_json TEXT NOT NULL,
                original_fingerprint TEXT NOT NULL,
                active_version INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL CHECK(status = 'ready'),
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO datasets VALUES "
            "('old', 'Old', 'old.csv', 'csv', 'old.csv', 5, 1, 1, '[]', 'fp', 1, 'ready', "
            "'2025-01-01T00:00:00+00:00')"
        )

    initialize(database_path)
    initialize(database_path)  # must be idempotent

    with sqlite3.connect(database_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(datasets)")}
        rows = connection.execute("SELECT id, owner_id FROM datasets").fetchall()
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert "owner_id" in columns
    assert rows == [("old", None)]
    assert {"users", "auth_sessions"} <= tables


# ---------------------------------------------------------------------------
# Session lifecycle
# ---------------------------------------------------------------------------


def test_logout_invalidates_the_server_side_session(signed_in):
    token = signed_in.cookies.get("insightai_session")
    assert token
    assert signed_in.get("/api/v1/auth/me").status_code == 200

    assert signed_in.post("/api/v1/auth/logout").status_code == 200

    # Replaying the old cookie must fail: logout is not just a cookie clear.
    replay = TestClient(main.app, cookies={})
    replay.cookies.set("insightai_session", token, path="/api/v1")
    with replay:
        assert replay.get("/api/v1/auth/me").status_code == 401
    assert signed_in.get("/api/v1/auth/me").status_code == 401


def test_expired_sessions_are_rejected(signed_in):
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        updated = connection.execute(
            "UPDATE auth_sessions SET expires_at = '2000-01-01T00:00:00+00:00'"
        ).rowcount
    assert updated == 1

    response = signed_in.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert signed_in.get("/api/v1/datasets").status_code == 401


def test_logging_in_again_after_expiry_restores_access(signed_in):
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        connection.execute(
            "UPDATE auth_sessions SET expires_at = '2000-01-01T00:00:00+00:00'"
        )
    assert signed_in.get("/api/v1/auth/me").status_code == 401

    login = signed_in.post(
        "/api/v1/auth/login",
        json={"email": "analyst@example.test", "password": PASSWORD},
    )
    assert login.status_code == 200
    signed_in.headers["X-CSRF-Token"] = signed_in.cookies.get("insightai_csrf")
    assert signed_in.get("/api/v1/auth/me").status_code == 200


def test_session_tokens_are_stored_only_as_hashes(signed_in):
    token = signed_in.cookies.get("insightai_session")
    csrf = signed_in.cookies.get("insightai_csrf")
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        row = connection.execute(
            "SELECT token_hash, csrf_hash FROM auth_sessions"
        ).fetchone()
        password_hash = connection.execute("SELECT password_hash FROM users").fetchone()[0]

    assert token not in row and csrf not in row
    assert len(row[0]) == 64 and len(row[1]) == 64  # sha256 hex
    assert password_hash.startswith("scrypt$")
    assert PASSWORD not in password_hash


def test_each_login_creates_an_independent_session(signed_in):
    first_token = signed_in.cookies.get("insightai_session")
    with TestClient(main.app) as second_device:
        login = second_device.post(
            "/api/v1/auth/login",
            json={"email": "analyst@example.test", "password": PASSWORD},
        )
        assert login.status_code == 200
        assert second_device.cookies.get("insightai_session") != first_token
        assert second_device.get("/api/v1/auth/me").status_code == 200
    assert signed_in.get("/api/v1/auth/me").status_code == 200


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------


def test_csrf_header_must_match_the_cookie(signed_in):
    signed_in.headers["X-CSRF-Token"] = "a-different-token"
    response = signed_in.post("/api/v1/auth/logout")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"


def test_forged_double_submit_token_is_rejected(signed_in):
    """Attacker sets cookie and header to the same value; the server also
    compares against the hash stored with the session."""
    forged = "attacker-chosen-value"
    signed_in.cookies.set("insightai_csrf", forged, path="/")
    signed_in.headers["X-CSRF-Token"] = forged

    response = signed_in.post("/api/v1/datasets", files={"file": ("x.csv", io.BytesIO(CSV), "text/csv")})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"


def test_csrf_not_required_for_safe_methods(signed_in):
    signed_in.headers.pop("X-CSRF-Token", None)

    assert signed_in.get("/api/v1/datasets").status_code == 200
    assert signed_in.get("/api/v1/auth/me").status_code == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_csrf_is_enforced_for_every_mutating_method(signed_in, method):
    dataset_id = _upload(signed_in)
    signed_in.headers.pop("X-CSRF-Token", None)

    response = signed_in.request(method, f"/api/v1/datasets/{dataset_id}")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"
    signed_in.headers["X-CSRF-Token"] = signed_in.cookies.get("insightai_csrf")
    assert signed_in.get(f"/api/v1/datasets/{dataset_id}").status_code == 200


# ---------------------------------------------------------------------------
# Cookies and configuration
# ---------------------------------------------------------------------------


def test_cookie_attributes(app_client):
    response = _sign_up(app_client, "cookies@example.test")
    cookies = {
        header.split("=", 1)[0]: header.lower()
        for header in response.headers.get_list("set-cookie")
    }

    session = cookies["insightai_session"]
    assert "httponly" in session
    assert "samesite=lax" in session
    assert "path=/api/v1" in session
    assert "max-age=1209600" in session  # 14 days

    csrf = cookies["insightai_csrf"]
    assert "httponly" not in csrf  # the SPA must be able to read it
    assert "samesite=lax" in csrf


def test_logout_clears_both_cookies(signed_in):
    response = signed_in.post("/api/v1/auth/logout")
    headers = [h.lower() for h in response.headers.get_list("set-cookie")]

    assert any(h.startswith("insightai_session=") and "max-age=0" in h for h in headers)
    assert any(h.startswith("insightai_csrf=") and "max-age=0" in h for h in headers)


def _import_main_in_subprocess(tmp_path, **env):
    return subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=BACKEND_DIR,
        env={
            **{k: v for k, v in os.environ.items() if not k.startswith("INSIGHTAI_")},
            "INSIGHTAI_DATA_DIR": str(tmp_path / "data"),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_production_refuses_to_start_without_secure_cookies(tmp_path):
    result = _import_main_in_subprocess(tmp_path, INSIGHTAI_ENV="production")

    assert result.returncode != 0
    assert "INSIGHTAI_COOKIE_SECURE must be true in production" in result.stderr


def test_production_starts_with_secure_cookies(tmp_path):
    result = _import_main_in_subprocess(
        tmp_path,
        INSIGHTAI_ENV="production",
        INSIGHTAI_COOKIE_SECURE="true",
        INSIGHTAI_RATE_LIMIT_HASH_KEY="test-stable-key",
        INSIGHTAI_TRUSTED_PROXY_CIDRS="127.0.0.1/32",
    )

    assert result.returncode == 0, result.stderr


def test_production_requires_stable_rate_limit_key_and_trusted_proxy_cidrs(tmp_path):
    missing_key = _import_main_in_subprocess(
        tmp_path,
        INSIGHTAI_ENV="production",
        INSIGHTAI_COOKIE_SECURE="true",
        INSIGHTAI_TRUSTED_PROXY_CIDRS="127.0.0.1/32",
    )
    missing_proxy = _import_main_in_subprocess(
        tmp_path,
        INSIGHTAI_ENV="production",
        INSIGHTAI_COOKIE_SECURE="true",
        INSIGHTAI_RATE_LIMIT_HASH_KEY="test-stable-key",
    )
    broad_proxy = _import_main_in_subprocess(
        tmp_path,
        INSIGHTAI_ENV="production",
        INSIGHTAI_COOKIE_SECURE="true",
        INSIGHTAI_RATE_LIMIT_HASH_KEY="test-stable-key",
        INSIGHTAI_TRUSTED_PROXY_CIDRS="0.0.0.0/0",
    )

    assert "INSIGHTAI_RATE_LIMIT_HASH_KEY" in missing_key.stderr
    assert "INSIGHTAI_TRUSTED_PROXY_CIDRS" in missing_proxy.stderr
    assert "cannot trust all IP addresses" in broad_proxy.stderr


def test_secure_flag_is_set_when_configured(app_client, monkeypatch):
    monkeypatch.setattr(main, "AUTH_COOKIE_SECURE", True)
    response = _sign_up(app_client, "secure@example.test")

    for header in response.headers.get_list("set-cookie"):
        assert "secure" in header.lower(), header


# ---------------------------------------------------------------------------
# Registration / login behaviour
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "short@example.test", "password": "too-short"},  # < 12 chars
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "no-tld@example", "password": PASSWORD},
        {"email": "has space@example.test", "password": PASSWORD},
        {"email": "ok@example.test", "password": "x" * 129},  # > 128 chars
        {"email": "ok@example.test"},
        {"password": PASSWORD},
    ],
)
def test_registration_rejects_invalid_input(app_client, payload):
    response = app_client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422
    assert "insightai_session" not in response.cookies
    assert app_client.get("/api/v1/auth/me").status_code == 401


def test_registration_is_open_to_any_valid_new_email(app_client):
    for index in range(3):
        with TestClient(main.app) as visitor:
            response = visitor.post(
                "/api/v1/auth/register",
                json={"email": f"visitor{index}@example.test", "password": PASSWORD},
            )
            assert response.status_code == 201
            assert visitor.get("/api/v1/auth/me").json()["email"] == f"visitor{index}@example.test"


def test_responses_never_expose_password_material(app_client):
    register = _sign_up(app_client, "private@example.test")
    login = app_client.post(
        "/api/v1/auth/login",
        json={"email": "private@example.test", "password": PASSWORD},
    )
    me = app_client.get("/api/v1/auth/me")

    for response in (register, login, me):
        assert set(response.json()) == {"id", "email", "created_at"}
        assert "scrypt" not in response.text
        assert PASSWORD not in response.text


def test_login_is_case_and_whitespace_insensitive_for_email(app_client):
    _sign_up(app_client, "MixedCase@Example.Test")

    with TestClient(main.app) as other_device:
        login = other_device.post(
            "/api/v1/auth/login",
            json={"email": "  mixedcase@EXAMPLE.test ", "password": PASSWORD},
        )
        assert login.status_code == 200
        assert login.json()["email"] == "mixedcase@example.test"


def test_login_failures_do_not_reveal_whether_an_account_exists(app_client):
    _sign_up(app_client, "exists@example.test")

    wrong_password = app_client.post(
        "/api/v1/auth/login",
        json={"email": "exists@example.test", "password": "wrong-password-here"},
    )
    unknown_account = app_client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.test", "password": "wrong-password-here"},
    )

    assert wrong_password.status_code == unknown_account.status_code == 401
    assert (
        wrong_password.json()["error"]["message"]
        == unknown_account.json()["error"]["message"]
    )
    assert "insightai_session" not in wrong_password.cookies


def test_login_rate_limit_is_separate_from_general_traffic(app_client, monkeypatch):
    _sign_up(app_client, "ratelimit@example.test")
    with connect(main.DATABASE_PATH) as connection:
        connection.execute("DELETE FROM rate_limit_buckets")
    monkeypatch.setattr(main, "AUTH_RATE_LIMIT_REQUESTS", 3)

    bad_login = {"email": "ratelimit@example.test", "password": "wrong-password-here"}
    statuses = [
        app_client.post("/api/v1/auth/login", json=bad_login).status_code
        for _ in range(4)
    ]

    assert statuses == [401, 401, 401, 429]
    limited = app_client.post("/api/v1/auth/login", json=bad_login)
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert limited.headers["retry-after"].isdigit()
    # General traffic is unaffected by exhausting the auth bucket.
    assert app_client.get("/api/v1/health").status_code == 200
    assert app_client.get("/api/v1/auth/me").status_code == 200
