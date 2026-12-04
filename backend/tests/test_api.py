import io
import json
import sqlite3

from openpyxl import Workbook
import pytest
from fastapi.testclient import TestClient

from app import main
from app.auth import hash_password, verify_password
from app.llm_provider import ToolPlan
from app.storage import (
    connect,
    get_version,
    initialize,
    insert_analyst_history,
    iso_now,
    list_versions,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    data_dir = tmp_path / "insightai"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "insightai.sqlite3")
    with TestClient(main.app) as test_client:
        registration = test_client.post(
            "/api/v1/auth/register",
            json={"email": "analyst@example.test", "password": "a-secure-test-password"},
        )
        assert registration.status_code == 201
        csrf_token = test_client.cookies.get("insightai_csrf")
        assert csrf_token
        test_client.headers["X-CSRF-Token"] = csrf_token
        yield test_client


def test_password_hash_uses_salt_and_verifies_without_storing_plaintext():
    first = hash_password("a-secure-password-for-test")
    second = hash_password("a-secure-password-for-test")

    assert first != second
    assert "a-secure-password-for-test" not in first
    assert verify_password("a-secure-password-for-test", first)
    assert not verify_password("incorrect-password", first)


def test_registration_assigns_existing_unowned_datasets_to_designated_account(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(main, "LEGACY_OWNER_EMAIL", "first@example.test")
    data_dir = tmp_path / "legacy-insightai"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "insightai.sqlite3")

    with TestClient(main.app) as test_client:
        from app.storage import insert_dataset

        dataset_id = "legacy-dataset"
        insert_dataset(
            main.DATABASE_PATH,
            {
                "id": dataset_id,
                "owner_id": None,
                "name": "Legacy data",
                "original_filename": "legacy.csv",
                "file_type": "csv",
                "storage_filename": "legacy.csv",
                "size_bytes": 10,
                "row_count": 1,
                "column_count": 1,
                "schema": [],
                "original_fingerprint": "fingerprint",
                "created_at": iso_now(),
                "version_id": "legacy-version",
            },
        )
        registration = test_client.post(
            "/api/v1/auth/register",
            json={"email": "first@example.test", "password": "a-secure-test-password"},
        )
        assert registration.status_code == 201
        csrf_token = test_client.cookies.get("insightai_csrf")
        assert csrf_token
        test_client.headers["X-CSRF-Token"] = csrf_token

        listed = test_client.get("/api/v1/datasets")
        assert [item["id"] for item in listed.json()["datasets"]] == [dataset_id]


def test_auth_register_login_me_and_logout(client):
    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": " ANALYST@example.test ", "password": "another-secure-password"},
    )
    assert duplicate.status_code == 409

    signed_out = client.post("/api/v1/auth/logout")
    assert signed_out.status_code == 200
    assert signed_out.json() == {"logged_out": True}
    assert client.get("/api/v1/auth/me").status_code == 401

    invalid_login = client.post(
        "/api/v1/auth/login",
        json={"email": "analyst@example.test", "password": "wrong-password"},
    )
    assert invalid_login.status_code == 401

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "ANALYST@example.test", "password": "a-secure-test-password"},
    )
    assert login.status_code == 200
    assert login.json()["email"] == "analyst@example.test"
    assert "password" not in login.json()
    session_cookie = next(
        header for header in login.headers.get_list("set-cookie")
        if header.startswith("insightai_session=")
    )
    assert "httponly" in session_cookie.casefold()
    csrf_token = client.cookies.get("insightai_csrf")
    assert csrf_token
    client.headers["X-CSRF-Token"] = csrf_token
    assert client.get("/api/v1/auth/me").json()["email"] == "analyst@example.test"


def test_api_requires_authentication_and_csrf_for_mutations(client):
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    unauthenticated = client.get("/api/v1/datasets")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHENTICATED"

    client.cookies.set(
        "insightai_session",
        "invalid-token",
        path="/api/v1",
    )
    mutation = client.post(
        "/api/v1/datasets",
        files={"file": ("sample.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    )
    assert mutation.status_code == 401


def test_users_cannot_list_or_access_another_users_dataset(client):
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("private.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    )
    assert uploaded.status_code == 201
    dataset_id = uploaded.json()["id"]

    with TestClient(main.app) as other_client:
        registration = other_client.post(
            "/api/v1/auth/register",
            json={"email": "other@example.test", "password": "another-secure-password"},
        )
        assert registration.status_code == 201
        csrf_token = other_client.cookies.get("insightai_csrf")
        assert csrf_token
        other_client.headers["X-CSRF-Token"] = csrf_token

        assert other_client.get("/api/v1/datasets").json() == {"datasets": []}
        assert other_client.get(f"/api/v1/datasets/{dataset_id}").status_code == 404
        assert (
            other_client.get(f"/api/v1/datasets/{dataset_id}/download").status_code
            == 404
        )


def test_csrf_header_is_required_even_with_a_valid_session(client):
    client.headers.pop("X-CSRF-Token", None)
    response = client.post(
        "/api/v1/datasets",
        files={"file": ("sample.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_REJECTED"


def test_upload_profile_preview_and_original_download(client):
    csv_content = b"region,revenue\nWest,120\nEast,90\nWest,\n"
    response = client.post(
        "/api/v1/datasets",
        files={"file": ("quarterly.csv", io.BytesIO(csv_content), "text/csv")},
    )

    assert response.status_code == 201
    dataset = response.json()
    assert dataset["row_count"] == 3
    assert dataset["column_count"] == 2
    assert dataset["original_fingerprint"]

    profile = client.get(f"/api/v1/datasets/{dataset['id']}/profile").json()
    assert profile["missing_cells"] == 1
    assert profile["columns"][1]["statistics"]["mean"] == 105.0

    preview = client.get(
        f"/api/v1/datasets/{dataset['id']}/preview?limit=1&offset=1"
    ).json()
    assert preview["rows"] == [{"region": "East", "revenue": 90.0}]

    download = client.get(f"/api/v1/datasets/{dataset['id']}/download")
    assert download.content == csv_content


def test_initialize_migrates_existing_analyst_history_without_losing_rows(tmp_path):
    database_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE analyst_history (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL,
                dataset_version_id TEXT NOT NULL,
                question TEXT NOT NULL,
                requested_mode TEXT NOT NULL,
                status TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO analyst_history VALUES (
                'legacy-analysis', 'dataset-1', 'version-1',
                'How many rows?', 'tool', 'answered',
                '{"answer":"Two rows."}', '2025-01-01T00:00:00+00:00'
            )
            """
        )

    initialize(database_path)
    initialize(database_path)

    with sqlite3.connect(database_path) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(analyst_history)")
        }
        legacy_record = connection.execute(
            "SELECT id, question, session_id FROM analyst_history"
        ).fetchone()
        sessions_table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'analyst_sessions'"
        ).fetchone()

    assert "session_id" in columns
    assert legacy_record == ("legacy-analysis", "How many rows?", None)
    assert sessions_table == ("analyst_sessions",)


def test_analyst_retention_prunes_expired_history_and_sessions_but_keeps_recent(
    client,
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("retention.csv", io.BytesIO(b"value\n1\n2\n"), "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    version = get_version(main.DATABASE_PATH, dataset_id, 1)
    assert version is not None
    old_timestamp = "2020-01-01T00:00:00+00:00"
    recent_timestamp = iso_now()
    session = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions",
        json={"title": "Expired session"},
    ).json()

    def save_history(analysis_id, created_at, session_id=None):
        insert_analyst_history(
            main.DATABASE_PATH,
            {
                "id": analysis_id,
                "dataset_id": dataset_id,
                "dataset_version_id": version["id"],
                "session_id": session_id,
                "question": "How many rows are there?",
                "requested_mode": "tool",
                "status": "answered",
                "response": {
                    "answer": "The dataset contains two rows.",
                    "execution": {"mode": "deterministic"},
                },
                "created_at": created_at,
            },
        )

    save_history("expired-one-off", old_timestamp)
    save_history("recent-one-off", recent_timestamp)
    save_history("expired-session-turn", old_timestamp, session["id"])
    with sqlite3.connect(main.DATABASE_PATH) as connection:
        connection.execute(
            "UPDATE analyst_sessions SET updated_at = ? WHERE id = ?",
            (old_timestamp, session["id"]),
        )

    deleted_history, deleted_sessions = main.prune_analyst_history(
        main.DATABASE_PATH, "2025-01-01T00:00:00+00:00"
    )

    assert (deleted_history, deleted_sessions) == (2, 1)
    retained_history = client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history"
    ).json()["analyses"]
    assert [item["id"] for item in retained_history] == ["recent-one-off"]
    assert client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions/{session['id']}"
    ).status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 200


def test_delete_dataset_removes_versions_audit_history_and_files_but_preserves_others(
    client,
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "remove-me.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,\n"),
                "text/csv",
            )
        },
    )
    preserved = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "keep-me.csv",
                io.BytesIO(b"region,revenue\nWest,90\n"),
                "text/csv",
            )
        },
    ).json()
    dataset = uploaded.json()
    dataset_id = dataset["id"]

    proposals_response = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/proposals"
    )
    assert proposals_response.status_code == 200
    proposals = proposals_response.json()["proposals"]
    assert proposals
    preview = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/preview",
        json={"operation_ids": [proposal["id"] for proposal in proposals]},
    )
    assert preview.status_code == 200
    for proposal in proposals:
        assert client.post(
            f"/api/v1/datasets/{dataset_id}/cleaning/operations/{proposal['id']}/approve"
        ).status_code == 200
    applied = client.post(f"/api/v1/datasets/{dataset_id}/cleaning/apply")
    assert applied.status_code == 200

    active_version = get_version(main.DATABASE_PATH, dataset_id, 2)
    assert active_version is not None
    analyst_session = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions",
        json={"title": "Session to delete"},
    )
    assert analyst_session.status_code == 201
    created_at = iso_now()
    insert_analyst_history(
        main.DATABASE_PATH,
        {
            "id": "deletion-history",
            "dataset_id": dataset_id,
            "dataset_version_id": active_version["id"],
            "question": "How many rows?",
            "requested_mode": "tool",
            "status": "answered",
            "response": {"answer": "There are 2 rows."},
            "created_at": created_at,
        },
    )
    file_paths = [
        main.UPLOAD_DIR / version["storage_filename"]
        for version in list_versions(main.DATABASE_PATH, dataset_id)
    ]
    assert all(path.exists() for path in file_paths)

    deleted = client.delete(f"/api/v1/datasets/{dataset_id}")

    assert deleted.status_code == 200
    assert deleted.json() == {"id": dataset_id, "deleted": True}
    assert all(not path.exists() for path in file_paths)
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 404
    assert client.get(
        f"/api/v1/datasets/{dataset_id}/cleaning/log"
    ).status_code == 404
    assert client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history"
    ).status_code == 404
    remaining = client.get("/api/v1/datasets").json()["datasets"]
    assert [item["id"] for item in remaining] == [preserved["id"]]
    preserved_version = get_version(main.DATABASE_PATH, preserved["id"], 1)
    assert preserved_version is not None
    assert (main.UPLOAD_DIR / preserved_version["storage_filename"]).exists()


def test_delete_unknown_dataset_returns_not_found(client):
    response = client.delete("/api/v1/datasets/missing")
    assert response.status_code == 404


def test_delete_dataset_restores_files_when_metadata_deletion_fails(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "restore-on-failure.csv",
                io.BytesIO(b"region,revenue\nWest,10\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]
    versions = list_versions(main.DATABASE_PATH, dataset_id)
    paths = [
        main.UPLOAD_DIR / version["storage_filename"] for version in versions
    ]

    def fail_delete(_database_path, _dataset_id):
        raise sqlite3.OperationalError("simulated metadata failure")

    monkeypatch.setattr(main, "delete_dataset_records", fail_delete)
    response = client.delete(f"/api/v1/datasets/{dataset_id}")

    assert response.status_code == 500
    assert "dataset was restored" in response.json()["error"]["message"]
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 200
    assert all(path.is_file() for path in paths)
    assert list(main.UPLOAD_DIR.glob(".delete-*")) == []


def test_active_csv_export_is_spreadsheet_safe_and_pdf_report_downloads(client):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarterly.csv",
                io.BytesIO(b"region,revenue\n=1+1,120\nWest,90\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    csv_response = client.get(f"/api/v1/datasets/{dataset_id}/export.csv")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert 'quarterly-v1-active.csv' in csv_response.headers["content-disposition"]
    assert b"'=1+1" in csv_response.content
    assert b"120" in csv_response.content

    pdf_response = client.get(f"/api/v1/datasets/{dataset_id}/report.pdf")
    assert pdf_response.status_code == 200
    assert pdf_response.headers["content-type"] == "application/pdf"
    assert 'quarterly-v1-report.pdf' in pdf_response.headers["content-disposition"]
    assert pdf_response.content.startswith(b"%PDF-")

    versioned_report = client.get(
        f"/api/v1/datasets/{dataset_id}/report.pdf?version=1"
    )
    assert versioned_report.status_code == 200
    assert 'quarterly-v1-report.pdf' in versioned_report.headers["content-disposition"]
    assert versioned_report.content.startswith(b"%PDF-")

    missing_csv = client.get("/api/v1/datasets/missing/export.csv")
    missing_report = client.get("/api/v1/datasets/missing/report.pdf")
    assert missing_csv.status_code == 404
    assert missing_report.status_code == 404
    missing_version_report = client.get(
        f"/api/v1/datasets/{dataset_id}/report.pdf?version=2"
    )
    assert missing_version_report.status_code == 404
    invalid_version_report = client.get(
        f"/api/v1/datasets/{dataset_id}/report.pdf?version=0"
    )
    assert invalid_version_report.status_code == 422


def test_analytics_chart_and_anomaly_endpoints_validate_and_bound_results(client):
    csv_content = (
        b"region,revenue,orders\n"
        b"West,10,1\nEast,20,2\nEast,20,2\nWest,100,10\n"
    )
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("quarterly.csv", io.BytesIO(csv_content), "text/csv")},
    )
    dataset_id = uploaded.json()["id"]

    summary = client.get(f"/api/v1/datasets/{dataset_id}/analytics")
    assert summary.status_code == 200
    assert summary.json()["quality_score"] == 92.5

    chart = client.post(
        f"/api/v1/datasets/{dataset_id}/charts",
        json={
            "chart_type": "bar",
            "x_column": "region",
            "y_column": "revenue",
            "aggregation": "sum",
            "max_points": 10,
        },
    )
    assert chart.status_code == 200
    assert chart.json()["points"] == [
        {"x": "West", "y": 110},
        {"x": "East", "y": 40},
    ]

    filtered_chart = client.post(
        f"/api/v1/datasets/{dataset_id}/charts",
        json={
            "chart_type": "bar",
            "x_column": "region",
            "y_column": "revenue",
            "filter_column": "region",
            "filter_value": "West",
        },
    )
    assert filtered_chart.status_code == 200
    assert filtered_chart.json()["points"] == [{"x": "West", "y": 110}]

    anomalies = client.post(
        f"/api/v1/datasets/{dataset_id}/anomalies",
        json={"columns": ["revenue"]},
    )
    assert anomalies.status_code == 200
    assert anomalies.json()["columns"][0]["anomaly_count"] == 1


def test_analyst_requires_provider_consent_for_ambiguous_questions(
    client, monkeypatch
):
    def should_not_create_provider():
        raise AssertionError("provider must not be created without consent")

    monkeypatch.setattr(main, "create_provider_from_environment", should_not_create_provider)

    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "small.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\n"),
                "text/csv",
            )
        },
    )
    response = client.post(
        f"/api/v1/datasets/{uploaded.json()['id']}/analyst",
        json={
            "question": "Predict next month's revenue",
            "provider_data_consent": False,
        },
    )

    assert response.status_code == 400
    assert "Consent is required" in response.json()["error"]["message"]


def test_analyst_runs_clear_local_question_without_provider_consent(
    client, monkeypatch
):
    def should_not_create_provider():
        raise AssertionError("local analysis must not access the provider")

    monkeypatch.setattr(
        main, "create_provider_from_environment", should_not_create_provider
    )
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "small.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\nWest,30\n"),
                "text/csv",
            )
        },
    )

    response = client.post(
        f"/api/v1/datasets/{uploaded.json()['id']}/analyst",
        json={
            "question": "What is the average revenue?",
            "provider_data_consent": False,
            "mode": "auto",
        },
    )

    assert response.status_code == 200
    assert response.json()["result"]["value"] == 20
    assert response.json()["execution"]["mode"] == "auto → deterministic"


def test_analyst_endpoint_executes_allowlisted_tool_and_returns_evidence(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarter.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\nWest,30\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    class FakeProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            assert question == "What is total revenue?"
            assert schema == [
                {"name": "region", "type": "text", "role": "category"},
                {"name": "revenue", "type": "integer", "role": "measure"},
            ]
            return ToolPlan(
                action="aggregate", column="revenue", aggregation="sum"
            )

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst",
        json={
            "question": "What is total revenue?",
            "provider_data_consent": True,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["answer"] == (
        "The sum of revenue is 60 (computed from 3 non-missing values)."
    )
    assert body["execution"]["mode"] == "tool-based"
    assert body["evidence"][0]["value"] == 60.0
    assert body["result"]["value"] == 60.0
    assert body["history_saved"] is False


def test_analyst_provider_timeout_falls_back_to_safe_local_analysis(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarter.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\nWest,30\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    class FailingProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            raise main.ProviderError("The AI provider did not respond in time.")

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FailingProvider()
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst",
        json={
            "question": "What is the average revenue?",
            "provider_data_consent": True,
            "mode": "tool",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["result"]["value"] == 20
    assert body["execution"]["mode"] == "deterministic fallback"
    assert body["warnings"] == [
        "Gemma was unavailable, so this clearly supported question was "
        "routed locally and calculated with Python."
    ]


def test_analyst_history_is_opt_in_scoped_to_dataset_and_reopenable(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarter.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    class FakeProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            return ToolPlan(action="aggregate", column="revenue", aggregation="sum")

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst",
        json={
            "question": "What is total revenue?",
            "provider_data_consent": True,
            "mode": "tool",
            "save_history": True,
        },
    )

    assert response.status_code == 200
    analysis = response.json()
    assert analysis["history_saved"] is True
    assert analysis["analysis_id"]
    assert analysis["dataset_version"] == 1

    history = client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history?limit=1"
    )
    assert history.status_code == 200
    assert len(history.json()["analyses"]) == 1
    item = history.json()["analyses"][0]
    assert item["id"] == analysis["analysis_id"]
    assert item["requested_mode"] == "tool"
    assert item["dataset_version"] == 1

    reopened = client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history/{analysis['analysis_id']}"
    )
    assert reopened.status_code == 200
    assert reopened.json()["answer"] == analysis["answer"]
    assert reopened.json()["result"] == analysis["result"]

    other_dataset = client.post(
        "/api/v1/datasets",
        files={"file": ("other.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    ).json()
    other_history = client.get(
        f"/api/v1/datasets/{other_dataset['id']}/analyst/history"
    )
    cross_dataset_reopen = client.get(
        f"/api/v1/datasets/{other_dataset['id']}/analyst/history/{analysis['analysis_id']}"
    )
    assert other_history.json()["analyses"] == []
    assert cross_dataset_reopen.status_code == 404


def test_analyst_sessions_persist_context_and_are_dataset_scoped(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarter.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]
    received_contexts = []

    class ContextProvider:
        model = "test-gemma"

        def select_tool(self, question, schema, context=None):
            received_contexts.append(context)
            return ToolPlan(action="row_count")

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: ContextProvider()
    )
    created = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions",
        json={"title": "  Revenue follow-up  "},
    )
    assert created.status_code == 201
    session = created.json()
    assert session["title"] == "Revenue follow-up"

    for question in ("How many rows are there?", "And how many rows total?"):
        response = client.post(
            f"/api/v1/datasets/{dataset_id}/analyst",
            json={
                "question": question,
                "provider_data_consent": True,
                "mode": "tool",
                "session_id": session["id"],
            },
        )
        assert response.status_code == 200
        assert response.json()["history_saved"] is True
        assert response.json()["session_id"] == session["id"]

    assert received_contexts[0] is None
    assert received_contexts[1] == [
        {
            "question": "How many rows are there?",
            "answer": "The active dataset contains 2 rows.",
        }
    ]
    detail = client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions/{session['id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["message_count"] == 2
    assert [turn["question"] for turn in detail.json()["messages"]] == [
        "How many rows are there?",
        "And how many rows total?",
    ]
    assert client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history"
    ).json()["analyses"] == []

    other_dataset = client.post(
        "/api/v1/datasets",
        files={"file": ("other.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    ).json()
    assert client.get(
        f"/api/v1/datasets/{other_dataset['id']}/analyst/sessions/{session['id']}"
    ).status_code == 404
    assert client.post(
        f"/api/v1/datasets/{other_dataset['id']}/analyst",
        json={
            "question": "How many rows are there?",
            "provider_data_consent": True,
            "session_id": session["id"],
        },
    ).status_code == 404


def test_analyst_history_write_failure_is_returned_as_warning(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("small.csv", io.BytesIO(b"value\n1\n2\n"), "text/csv")},
    )

    class FakeProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            return ToolPlan(action="row_count")

    def fail_history_write(database_path, record):
        raise sqlite3.OperationalError("disk is unavailable")

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    monkeypatch.setattr(main, "insert_analyst_history", fail_history_write)
    response = client.post(
        f"/api/v1/datasets/{uploaded.json()['id']}/analyst",
        json={
            "question": "How many rows are there?",
            "provider_data_consent": True,
            "save_history": True,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["history_saved"] is False
    assert any("could not be saved to local history" in warning for warning in body["warnings"])


def test_analyst_sql_mode_runs_validated_query_and_exposes_query_evidence(
    client, monkeypatch
):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "quarter.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\nWest,30\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    class FakeProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            return ToolPlan(action="unsupported")

        def draft_sql(self, question, schema):
            return "SELECT SUM(revenue) AS total FROM active_dataset"

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/analyst",
        json={
            "question": "What is total revenue?",
            "provider_data_consent": True,
            "mode": "sql",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["execution"]["mode"] == "sql"
    assert body["result"]["rows"] == [{"total": 60}]
    assert "active_dataset" in body["proposal"]["sql"]


def test_analyst_sql_mode_blocks_mutating_statement(client, monkeypatch):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "small.csv",
                io.BytesIO(b"value\n1\n2\n"),
                "text/csv",
            )
        },
    )

    class FakeProvider:
        model = "test-gemma"

        def select_tool(self, question, schema):
            return ToolPlan(action="unsupported")

        def draft_sql(self, question, schema):
            return "DELETE FROM active_dataset"

    monkeypatch.setattr(
        main, "create_provider_from_environment", lambda: FakeProvider()
    )
    response = client.post(
        f"/api/v1/datasets/{uploaded.json()['id']}/analyst",
        json={
            "question": "Delete all rows",
            "provider_data_consent": True,
            "mode": "sql",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "blocked"
    assert response.json()["result"] is None


@pytest.mark.parametrize("mode", ["tool", "sql"])
def test_analyst_uses_local_analysis_when_provider_key_is_missing(
    client, monkeypatch, mode
):
    monkeypatch.delenv("GEMMA_API_KEY", raising=False)
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "small.csv",
                io.BytesIO(b"value\n1\n2\n"),
                "text/csv",
            )
        },
    )

    response = client.post(
        f"/api/v1/datasets/{uploaded.json()['id']}/analyst",
        json={
            "question": "How many rows are there?",
            "provider_data_consent": True,
            "mode": mode,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    if mode == "tool":
        assert body["result"] == {"action": "row_count", "row_count": 2}
        assert body["execution"]["mode"] == "deterministic fallback"
        assert "AI planning is unavailable" in body["warnings"][0]
    else:
        assert body["result"]["rows"] == [{"row_count": 2}]
        assert body["execution"]["mode"] == "sql → deterministic fallback"


def test_chart_and_anomaly_endpoints_reject_untrusted_column_names(client):
    uploaded = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "small.csv",
                io.BytesIO(b"region,revenue\nWest,10\nEast,20\nWest,100\nEast,15\n"),
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]

    chart = client.post(
        f"/api/v1/datasets/{dataset_id}/charts",
        json={"chart_type": "scatter", "x_column": "region", "y_column": "revenue"},
    )
    anomaly = client.post(
        f"/api/v1/datasets/{dataset_id}/anomalies",
        json={"columns": ["region"]},
    )
    missing = client.post(
        f"/api/v1/datasets/{dataset_id}/charts",
        json={"chart_type": "bar", "x_column": "not_a_column"},
    )

    assert chart.status_code == 422
    assert "numeric x-axis" in chart.json()["error"]["message"]
    assert anomaly.status_code == 422
    assert "requires numeric" in anomaly.json()["error"]["message"]
    assert missing.status_code == 422
    assert "does not exist" in missing.json()["error"]["message"]


@pytest.mark.parametrize(
    ("filename", "content", "expected_status"),
    [
        ("dataset.json", b'{"a":1}', 415),
        ("dataset.csv", b"\xff\xfe", 422),
        ("empty.csv", b"", 422),
    ],
)
def test_upload_rejects_unsupported_or_invalid_files(
    client, filename, content, expected_status
):
    response = client.post(
        "/api/v1/datasets",
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )

    assert response.status_code == expected_status
    assert response.json()["error"]["message"]


def test_missing_dataset_returns_error_envelope(client):
    response = client.get("/api/v1/datasets/not-a-dataset/profile")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_xlsx_upload_is_parsed_and_client_path_is_not_used_for_storage(client):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["region", "revenue"])
    sheet.append(["West", 125])
    contents = io.BytesIO()
    workbook.save(contents)

    response = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "../../quarter.xlsx",
                contents.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 201
    dataset = response.json()
    assert dataset["original_filename"] == "quarter.xlsx"
    assert client.get(f"/api/v1/datasets/{dataset['id']}/preview").json()["rows"] == [
        {"region": "West", "revenue": 125}
    ]


def test_xlsx_upload_rejects_non_workbook_zip(client):
    response = client.post(
        "/api/v1/datasets",
        files={"file": ("invalid.xlsx", io.BytesIO(b"not a workbook"), "application/octet-stream")},
    )

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE"


def test_upload_rejects_mismatched_mime_type(client):
    response = client.post(
        "/api/v1/datasets",
        files={"file": ("dataset.csv", io.BytesIO(b"a,b\n1,2\n"), "image/png")},
    )

    assert response.status_code == 415


def test_preview_query_limits_are_validated(client):
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("limits.csv", io.BytesIO(b"value\n1\n"), "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    response = client.get(
        f"/api/v1/datasets/{dataset_id}/preview?limit=101"
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]


def test_request_id_is_returned_for_success_and_http_errors(client):
    success = client.get("/api/v1/health")
    assert success.status_code == 200
    assert success.headers["x-request-id"]

    error = client.get("/api/v1/datasets/missing")
    assert error.status_code == 404
    assert error.headers["x-request-id"] == error.json()["error"]["request_id"]


def test_rate_limit_returns_retry_metadata_and_request_id(client, monkeypatch):
    with connect(main.DATABASE_PATH) as connection:
        connection.execute("DELETE FROM rate_limit_buckets")
    monkeypatch.setattr(main, "RATE_LIMIT_REQUESTS", 1)
    monkeypatch.setattr(main, "AI_RATE_LIMIT_REQUESTS", 1)
    first = client.get("/api/v1/health")
    limited = client.get("/api/v1/health")

    assert first.status_code == 200
    assert limited.status_code == 429
    assert limited.headers["retry-after"].isdigit()
    assert limited.headers["x-request-id"] == limited.json()["error"]["request_id"]
    assert limited.json()["error"]["code"] == "RATE_LIMITED"


def test_ai_rate_limit_is_separate_and_logs_are_json_without_raw_request_data(
    client, monkeypatch, caplog
):
    caplog.set_level("INFO", logger="app.main")
    with connect(main.DATABASE_PATH) as connection:
        connection.execute("DELETE FROM rate_limit_buckets")
    monkeypatch.setattr(main, "RATE_LIMIT_REQUESTS", 10)
    monkeypatch.setattr(main, "AI_RATE_LIMIT_REQUESTS", 1)

    first = client.post(
        "/api/v1/datasets/not-a-real-dataset/analyst?token=do-not-log",
        json={
            "question": "never include this question in logs",
            "provider_data_consent": False,
        },
    )
    second = client.post(
        "/api/v1/datasets/not-a-real-dataset/analyst",
        json={"question": "another request"},
    )

    assert first.status_code == 404
    assert second.status_code == 429
    request_logs = [
        record.getMessage()
        for record in caplog.records
        if '"event":"api_request"' in record.getMessage()
    ]
    assert len(request_logs) == 2
    first_log = json.loads(request_logs[0])
    assert first_log["route"] == "/api/v1/datasets/{dataset_id}/analyst"
    assert first_log["status"] == 404
    assert all(
        secret not in "\n".join(request_logs)
        for secret in ("do-not-log", "never include this question")
    )


def test_unhandled_error_returns_generic_message_and_request_id(
    tmp_path, monkeypatch
):
    data_dir = tmp_path / "unexpected-error"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "insightai.sqlite3")

    def fail_list_datasets(_database_path):
        raise RuntimeError("sensitive internal details")

    monkeypatch.setattr(main, "list_datasets", fail_list_datasets)
    with TestClient(main.app, raise_server_exceptions=False) as failing_client:
        registration = failing_client.post(
            "/api/v1/auth/register",
            json={"email": "error@example.test", "password": "a-secure-test-password"},
        )
        csrf_token = failing_client.cookies.get("insightai_csrf")
        failing_client.headers["X-CSRF-Token"] = csrf_token or ""
        response = failing_client.get("/api/v1/datasets")

    assert response.status_code == 500
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "sensitive internal details" not in response.text


def test_cleaning_requires_explicit_approval_creates_versions_and_restores_original(client):
    original = b'region,revenue\n" West ",10\nEast,\nEast,30\nEast,30\n'
    upload = client.post(
        "/api/v1/datasets",
        files={"file": ("sales.csv", io.BytesIO(original), "text/csv")},
    )
    dataset = upload.json()
    dataset_id = dataset["id"]

    proposals_response = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/proposals"
    )
    assert proposals_response.status_code == 200
    proposals = proposals_response.json()["proposals"]
    assert [item["operation_type"] for item in proposals] == [
        "trim_whitespace",
        "fill_missing",
        "drop_duplicates",
    ]
    assert all(item["status"] == "proposed" for item in proposals)
    unpreviewed_approval = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/operations/{proposals[0]['id']}/approve"
    )
    assert unpreviewed_approval.status_code == 409
    assert "Preview the impact" in unpreviewed_approval.json()["error"]["message"]

    preview_response = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/preview",
        json={"operation_ids": [item["id"] for item in proposals]},
    )
    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert preview["before"]["missing_cells"] == 1
    assert preview["before"]["duplicate_rows"] == 1
    assert preview["after"]["missing_cells"] == 0
    assert preview["after"]["duplicate_rows"] == 0
    assert preview["before"]["row_count"] == 4
    assert preview["after"]["row_count"] == 2
    assert client.get(f"/api/v1/datasets/{dataset_id}/download").content == original

    apply_without_approval = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/apply"
    )
    assert apply_without_approval.status_code == 409
    assert client.get(f"/api/v1/datasets/{dataset_id}/preview").json()["row_count"] == 4

    for proposal in proposals:
        approved = client.post(
            f"/api/v1/datasets/{dataset_id}/cleaning/operations/{proposal['id']}/approve"
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"

    apply_response = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/apply"
    )
    assert apply_response.status_code == 200
    assert apply_response.json()["active_version"] == 2
    cleaned_preview = client.get(
        f"/api/v1/datasets/{dataset_id}/preview?limit=10"
    ).json()
    assert cleaned_preview["row_count"] == 2
    assert cleaned_preview["rows"][0]["region"] == "West"
    assert cleaned_preview["rows"][1]["revenue"] == 30
    cleaned_profile = client.get(f"/api/v1/datasets/{dataset_id}/profile").json()
    assert cleaned_profile["missing_cells"] == 0
    assert cleaned_profile["duplicate_rows"] == 0
    assert client.get(f"/api/v1/datasets/{dataset_id}/download").content == original

    log = client.get(f"/api/v1/datasets/{dataset_id}/cleaning/log").json()["proposals"]
    assert all(operation["status"] == "applied" for operation in log)
    assert all(operation["before_metrics"] for operation in log)
    assert all(operation["after_metrics"] for operation in log)

    restored = client.post(f"/api/v1/datasets/{dataset_id}/restore-original")
    assert restored.status_code == 200
    assert restored.json()["active_version"] == 3
    assert client.get(f"/api/v1/datasets/{dataset_id}/preview?limit=10").json()[
        "row_count"
    ] == 4
    restored_profile = client.get(f"/api/v1/datasets/{dataset_id}/profile").json()
    assert restored_profile["missing_cells"] == 1
    assert restored_profile["duplicate_rows"] == 1
    versions = client.get(f"/api/v1/datasets/{dataset_id}/versions").json()["versions"]
    assert len(versions) == 3
    assert versions[0]["version_number"] == 3
    assert versions[0]["is_active"] is True
    final_log = client.get(f"/api/v1/datasets/{dataset_id}/cleaning/log").json()["proposals"]
    assert any(operation["operation_type"] == "restore_original" for operation in final_log)


def test_cleaning_reject_and_preview_validation(client):
    upload = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "data.csv",
                io.BytesIO(b"name,score\n Alpha ,2\nBeta,\n"),
                "text/csv",
            )
        },
    )
    dataset_id = upload.json()["id"]
    proposal = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/proposals"
    ).json()["proposals"][0]

    rejected = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/operations/{proposal['id']}/reject"
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    invalid_preview = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/preview",
        json={"operation_ids": [proposal["id"], proposal["id"]]},
    )
    assert invalid_preview.status_code == 422
    apply_rejected = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/apply"
    )
    assert apply_rejected.status_code == 409
    assert client.get(f"/api/v1/datasets/{dataset_id}/profile").json()[
        "missing_cells"
    ] == 1


def test_xlsx_cleaning_creates_readable_version_and_preserves_original(client):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["region", "revenue"])
    sheet.append([" West ", 2])
    sheet.append(["East", None])
    sheet.append(["East", 4])
    contents = io.BytesIO()
    workbook.save(contents)
    original = contents.getvalue()
    upload = client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "report.xlsx",
                original,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    dataset_id = upload.json()["id"]
    proposals = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/proposals"
    ).json()["proposals"]
    assert len(proposals) == 2
    preview = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/preview",
        json={"operation_ids": [proposal["id"] for proposal in proposals]},
    )
    assert preview.status_code == 200
    for proposal in proposals:
        assert client.post(
            f"/api/v1/datasets/{dataset_id}/cleaning/operations/{proposal['id']}/approve"
        ).status_code == 200

    applied = client.post(f"/api/v1/datasets/{dataset_id}/cleaning/apply")
    assert applied.status_code == 200
    assert applied.json()["active_version"] == 2
    rows = client.get(f"/api/v1/datasets/{dataset_id}/preview?limit=10").json()["rows"]
    assert rows == [
        {"region": "West", "revenue": 2},
        {"region": "East", "revenue": 3},
        {"region": "East", "revenue": 4},
    ]
    assert client.get(f"/api/v1/datasets/{dataset_id}/download").content == original
