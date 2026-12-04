from __future__ import annotations

import io
import os
import uuid
import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from fastapi.testclient import TestClient

from app import main
from app.storage import get_version, insert_analyst_history, iso_now

DATABASE_URL = os.getenv("INSIGHTAI_TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="Set INSIGHTAI_TEST_DATABASE_URL to run PostgreSQL integration tests.",
)


@pytest.fixture
def postgres_client(tmp_path, monkeypatch):
    schema = f"insightai_test_{uuid.uuid4().hex}"
    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute(f'CREATE SCHEMA "{schema}"')

    test_database_url = make_conninfo(
        DATABASE_URL, options=f"-c search_path={schema}"
    )

    data_dir = tmp_path / "postgres-insightai"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", test_database_url)
    try:
        with TestClient(main.app) as client:
            registration = client.post(
                "/api/v1/auth/register",
                json={
                    "email": "analyst@example.test",
                    "password": "a-secure-test-password",
                },
            )
            assert registration.status_code == 201
            csrf_token = client.cookies.get("insightai_csrf")
            assert csrf_token
            client.headers["X-CSRF-Token"] = csrf_token
            yield client
    finally:
        with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
            connection.execute(f'DROP SCHEMA "{schema}" CASCADE')


def test_postgres_upload_clean_history_and_download_flow(postgres_client):
    uploaded = postgres_client.post(
        "/api/v1/datasets",
        files={
            "file": (
                "sales.csv",
                io.BytesIO(b"region,revenue\n West ,10\nEast,\nEast,20\nEast,20\n"),
                "text/csv",
            )
        },
    )
    assert uploaded.status_code == 201
    dataset = uploaded.json()
    dataset_id = dataset["id"]

    proposals = postgres_client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/proposals"
    ).json()["proposals"]
    preview = postgres_client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/preview",
        json={"operation_ids": [item["id"] for item in proposals]},
    )
    assert preview.status_code == 200
    for operation in proposals:
        approved = postgres_client.post(
            f"/api/v1/datasets/{dataset_id}/cleaning/operations/{operation['id']}/approve"
        )
        assert approved.status_code == 200

    applied = postgres_client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning/apply"
    )
    assert applied.status_code == 200
    assert applied.json()["active_version"] == 2

    csv_response = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/export.csv"
    )
    assert csv_response.status_code == 200
    assert b"West,10" in csv_response.content
    assert b"East,20" in csv_response.content

    pdf_response = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/report.pdf"
    )
    assert pdf_response.status_code == 200
    assert pdf_response.content.startswith(b"%PDF-")
    original_version_report = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/report.pdf?version=1"
    )
    assert original_version_report.status_code == 200
    assert 'sales-v1-report.pdf' in original_version_report.headers["content-disposition"]
    assert original_version_report.content.startswith(b"%PDF-")

    version = get_version(main.DATABASE_PATH, dataset_id, 2)
    assert version is not None
    created_at = iso_now()
    session_response = postgres_client.post(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions",
        json={"title": "PostgreSQL session"},
    )
    assert session_response.status_code == 201
    session_id = session_response.json()["id"]
    response = {
        "question": "How many rows?",
        "status": "answered",
        "answer": "There are 2 rows.",
        "execution": {"mode": "tool-based", "provider": "test", "model": "test", "action": "row_count", "latency_ms": 1},
        "proposal": {"action": "row_count"},
        "result": {"row_count": 2},
        "evidence": [],
        "warnings": [],
        "analysis_id": "analysis-test",
        "history_saved": True,
        "created_at": created_at,
        "dataset_version": 2,
    }
    insert_analyst_history(
        main.DATABASE_PATH,
        {
            "id": "analysis-test",
            "dataset_id": dataset_id,
            "dataset_version_id": version["id"],
            "question": response["question"],
            "requested_mode": "tool",
            "status": "answered",
            "response": response,
            "created_at": created_at,
        },
    )
    session_message = {
        **response,
        "question": "And how many rows?",
        "analysis_id": "session-analysis",
        "session_id": session_id,
    }
    insert_analyst_history(
        main.DATABASE_PATH,
        {
            "id": "session-analysis",
            "dataset_id": dataset_id,
            "dataset_version_id": version["id"],
            "session_id": session_id,
            "question": "And how many rows?",
            "requested_mode": "tool",
            "status": "answered",
            "response": session_message,
            "created_at": iso_now(),
        },
    )
    session_detail = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/sessions/{session_id}"
    )
    assert session_detail.status_code == 200
    assert session_detail.json()["message_count"] == 1
    assert session_detail.json()["messages"][0]["dataset_version"] == 2
    history = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history"
    )
    assert history.status_code == 200
    assert history.json()["analyses"][0]["answer"] == "There are 2 rows."
    reopened = postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history/analysis-test"
    )
    assert reopened.status_code == 200
    assert reopened.json()["dataset_version"] == 2

    upload_dir = main.UPLOAD_DIR
    assert list(upload_dir.iterdir())
    deleted = postgres_client.delete(f"/api/v1/datasets/{dataset_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"id": dataset_id, "deleted": True}
    assert list(upload_dir.iterdir()) == []
    assert postgres_client.get(
        f"/api/v1/datasets/{dataset_id}/analyst/history"
    ).status_code == 404
