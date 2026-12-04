from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row


STORAGE_ERRORS = (sqlite3.Error, psycopg.Error)
DatabaseTarget = Path | str


class PostgresConnection:
    def __init__(self, database_url: str):
        self._connection = psycopg.connect(database_url, row_factory=dict_row)

    def __enter__(self) -> PostgresConnection:
        self._connection.__enter__()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> bool:
        return self._connection.__exit__(exc_type, exc_value, traceback)

    def execute(
        self, query: str, parameters: tuple[Any, ...] | list[Any] = ()
    ) -> Any:
        return self._connection.execute(
            re.sub(r"\?", "%s", query), parameters
        )

    def executemany(
        self, query: str, parameters: list[tuple[Any, ...]]
    ) -> Any:
        with self._connection.cursor() as cursor:
            cursor.executemany(re.sub(r"\?", "%s", query), parameters)
            return cursor.rowcount


def connect(database_path: DatabaseTarget) -> Any:
    if isinstance(database_path, str):
        return PostgresConnection(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(database_path: DatabaseTarget) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rate_limit_buckets (
                client_key TEXT NOT NULL,
                category TEXT NOT NULL,
                window_start INTEGER NOT NULL,
                request_count INTEGER NOT NULL,
                PRIMARY KEY (client_key, category)
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_limit_buckets_window "
            "ON rate_limit_buckets(window_start)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS datasets (
                id TEXT PRIMARY KEY,
                owner_id TEXT REFERENCES users(id),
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
        if isinstance(database_path, str):
            connection.execute(
                "ALTER TABLE datasets ADD COLUMN IF NOT EXISTS "
                "owner_id TEXT REFERENCES users(id)"
            )
        else:
            dataset_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(datasets)"
                ).fetchall()
            }
            if "owner_id" not in dataset_columns:
                connection.execute(
                    "ALTER TABLE datasets ADD COLUMN owner_id TEXT "
                    "REFERENCES users(id)"
                )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_datasets_owner_created "
            "ON datasets(owner_id, created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_auth_sessions_user_expiry "
            "ON auth_sessions(user_id, expires_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS dataset_versions (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL REFERENCES datasets(id),
                version_number INTEGER NOT NULL,
                storage_filename TEXT NOT NULL UNIQUE,
                parent_version_id TEXT REFERENCES dataset_versions(id),
                change_summary TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(dataset_id, version_number)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS cleaning_operations (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL REFERENCES datasets(id),
                dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id),
                column_name TEXT,
                operation_type TEXT NOT NULL,
                parameters_json TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('proposed', 'approved', 'rejected', 'applied', 'failed')),
                rows_affected INTEGER,
                cells_affected INTEGER,
                before_metrics_json TEXT,
                after_metrics_json TEXT,
                previewed_at TEXT,
                created_at TEXT NOT NULL,
                applied_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analyst_sessions (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL REFERENCES datasets(id),
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS analyst_history (
                id TEXT PRIMARY KEY,
                dataset_id TEXT NOT NULL REFERENCES datasets(id),
                dataset_version_id TEXT NOT NULL REFERENCES dataset_versions(id),
                session_id TEXT REFERENCES analyst_sessions(id),
                question TEXT NOT NULL,
                requested_mode TEXT NOT NULL CHECK(requested_mode IN ('auto', 'tool', 'sql')),
                status TEXT NOT NULL CHECK(status IN ('answered', 'unsupported', 'blocked')),
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_analyst_history_dataset_created "
            "ON analyst_history(dataset_id, created_at DESC)"
        )
        if isinstance(database_path, str):
            connection.execute(
                "ALTER TABLE analyst_history ADD COLUMN IF NOT EXISTS "
                "session_id TEXT REFERENCES analyst_sessions(id)"
            )
            connection.execute(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1
                        FROM pg_constraint c
                        JOIN pg_attribute a
                            ON a.attrelid = c.conrelid
                            AND a.attname = 'session_id'
                            AND a.attnum = ANY(c.conkey)
                        WHERE c.conrelid = 'analyst_history'::regclass
                            AND c.contype = 'f'
                    ) THEN
                        ALTER TABLE analyst_history
                            ADD CONSTRAINT fk_analyst_history_session
                            FOREIGN KEY (session_id)
                            REFERENCES analyst_sessions(id);
                    END IF;
                END
                $$;
                """
            )
            connection.execute(
                "ALTER TABLE cleaning_operations ADD COLUMN IF NOT EXISTS previewed_at TEXT"
            )
        else:
            history_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(analyst_history)"
                ).fetchall()
            }
            if "session_id" not in history_columns:
                connection.execute(
                    "ALTER TABLE analyst_history ADD COLUMN session_id TEXT "
                    "REFERENCES analyst_sessions(id)"
                )
            operation_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(cleaning_operations)"
                ).fetchall()
            }
            if "previewed_at" not in operation_columns:
                connection.execute(
                    "ALTER TABLE cleaning_operations ADD COLUMN previewed_at TEXT"
                )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_cleaning_dataset_created "
            "ON cleaning_operations(dataset_id, created_at)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_analyst_history_session_created "
            "ON analyst_history(session_id, created_at, id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_analyst_sessions_dataset_updated "
            "ON analyst_sessions(dataset_id, updated_at DESC)"
        )
        legacy_datasets = connection.execute(
            """
            SELECT d.* FROM datasets d
            LEFT JOIN dataset_versions v
                ON v.dataset_id = d.id AND v.version_number = 1
            WHERE v.id IS NULL
            """
        ).fetchall()
        for dataset in legacy_datasets:
            version_id = str(uuid.uuid4())
            connection.execute(
                """
                INSERT INTO dataset_versions (
                    id, dataset_id, version_number, storage_filename,
                    parent_version_id, change_summary, created_at
                ) VALUES (?, ?, 1, ?, NULL, ?, ?)
                """,
                (
                    version_id,
                    dataset["id"],
                    dataset["storage_filename"],
                    json.dumps({"operation": "upload", "version": 1}),
                    dataset["created_at"],
                ),
            )


def insert_dataset(database_path: DatabaseTarget, dataset: dict[str, Any]) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO datasets (
                id, owner_id, name, original_filename, file_type, storage_filename,
                size_bytes, row_count, column_count, schema_json,
                original_fingerprint, active_version, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'ready', ?)
            """,
            (
                dataset["id"],
                dataset["owner_id"],
                dataset["name"],
                dataset["original_filename"],
                dataset["file_type"],
                dataset["storage_filename"],
                dataset["size_bytes"],
                dataset["row_count"],
                dataset["column_count"],
                json.dumps(dataset["schema"], allow_nan=False),
                dataset["original_fingerprint"],
                dataset["created_at"],
            ),
        )
        connection.execute(
            """
            INSERT INTO dataset_versions (
                id, dataset_id, version_number, storage_filename,
                parent_version_id, change_summary, created_at
            ) VALUES (?, ?, 1, ?, NULL, ?, ?)
            """,
            (
                dataset["version_id"],
                dataset["id"],
                dataset["storage_filename"],
                json.dumps({"operation": "upload", "version": 1}),
                dataset["created_at"],
            ),
        )


def get_dataset(
    database_path: DatabaseTarget, dataset_id: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM datasets WHERE id = ?", (dataset_id,)
        ).fetchone()
    return dict(row) if row else None


def list_datasets(
    database_path: DatabaseTarget, owner_id: str
) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        rows = connection.execute(
            "SELECT * FROM datasets WHERE owner_id = ? ORDER BY created_at DESC",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def create_user(
    database_path: DatabaseTarget,
    user_id: str,
    email: str,
    password_hash: str,
    created_at: str,
) -> dict[str, Any]:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO users (id, email, password_hash, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, email, password_hash, created_at),
        )
        row = connection.execute(
            "SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return dict(row)


def get_user_by_email(
    database_path: DatabaseTarget, email: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
    return dict(row) if row else None


def get_user_by_id(
    database_path: DatabaseTarget, user_id: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            "SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    return dict(row) if row else None


def claim_unowned_datasets_for_designated_owner(
    database_path: DatabaseTarget, owner_id: str
) -> int:
    with connect(database_path) as connection:
        result = connection.execute(
            "UPDATE datasets SET owner_id = ? WHERE owner_id IS NULL", (owner_id,)
        )
    return max(result.rowcount, 0)


def create_auth_session(
    database_path: DatabaseTarget,
    token_hash: str,
    user_id: str,
    csrf_hash: str,
    expires_at: str,
    created_at: str,
) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO auth_sessions (
                token_hash, user_id, csrf_hash, expires_at, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (token_hash, user_id, csrf_hash, expires_at, created_at),
        )


def get_auth_session(
    database_path: DatabaseTarget, token_hash: str, now: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT s.token_hash, s.user_id, s.csrf_hash, s.expires_at,
                u.email, u.created_at AS user_created_at
            FROM auth_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()
    return dict(row) if row else None


def delete_auth_session(database_path: DatabaseTarget, token_hash: str) -> None:
    with connect(database_path) as connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,)
        )


def delete_dataset(
    database_path: DatabaseTarget, dataset_id: str
) -> list[str] | None:
    with connect(database_path) as connection:
        dataset = connection.execute(
            "SELECT storage_filename FROM datasets WHERE id = ?", (dataset_id,)
        ).fetchone()
        if dataset is None:
            return None

        versions = connection.execute(
            "SELECT storage_filename FROM dataset_versions WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchall()
        filenames = list(
            dict.fromkeys(
                [dataset["storage_filename"]]
                + [version["storage_filename"] for version in versions]
            )
        )

        connection.execute(
            "DELETE FROM analyst_history WHERE dataset_id = ?", (dataset_id,)
        )
        connection.execute(
            "DELETE FROM analyst_sessions WHERE dataset_id = ?", (dataset_id,)
        )
        connection.execute(
            "DELETE FROM cleaning_operations WHERE dataset_id = ?", (dataset_id,)
        )
        connection.execute(
            "UPDATE dataset_versions SET parent_version_id = NULL WHERE dataset_id = ?",
            (dataset_id,),
        )
        connection.execute(
            "DELETE FROM dataset_versions WHERE dataset_id = ?", (dataset_id,)
        )
        connection.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
    return filenames


def get_version(
    database_path: DatabaseTarget, dataset_id: str, version_number: int
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT * FROM dataset_versions
            WHERE dataset_id = ? AND version_number = ?
            """,
            (dataset_id, version_number),
        ).fetchone()
    return dict(row) if row else None


def list_versions(database_path: DatabaseTarget, dataset_id: str) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM dataset_versions
            WHERE dataset_id = ?
            ORDER BY version_number DESC
            """,
            (dataset_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_operations(
    database_path: DatabaseTarget, dataset_id: str, version_id: str | None = None
) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        if version_id is None:
            rows = connection.execute(
                """
                SELECT * FROM cleaning_operations
                WHERE dataset_id = ?
                ORDER BY created_at DESC
                """,
                (dataset_id,),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT * FROM cleaning_operations
                WHERE dataset_id = ? AND dataset_version_id = ?
                ORDER BY created_at ASC
                """,
                (dataset_id, version_id),
            ).fetchall()
    return [dict(row) for row in rows]


def get_operation(
    database_path: DatabaseTarget, dataset_id: str, operation_id: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT * FROM cleaning_operations
            WHERE dataset_id = ? AND id = ?
            """,
            (dataset_id, operation_id),
        ).fetchone()
    return dict(row) if row else None


def insert_operations(
    database_path: DatabaseTarget, operations: list[dict[str, Any]]
) -> None:
    with connect(database_path) as connection:
        connection.executemany(
            """
            INSERT INTO cleaning_operations (
                id, dataset_id, dataset_version_id, column_name,
                operation_type, parameters_json, status, rows_affected,
                cells_affected, previewed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'proposed', ?, ?, NULL, ?)
            """,
            [
                (
                    item["id"],
                    item["dataset_id"],
                    item["dataset_version_id"],
                    item["column_name"],
                    item["operation_type"],
                    json.dumps(item["parameters"], allow_nan=False),
                    item["rows_affected"],
                    item["cells_affected"],
                    item["created_at"],
                )
                for item in operations
            ],
        )


def mark_operations_previewed(
    database_path: DatabaseTarget,
    dataset_id: str,
    version_id: str,
    operation_ids: list[str],
    previewed_at: str,
) -> None:
    placeholders = ",".join("?" for _ in operation_ids)
    with connect(database_path) as connection:
        connection.execute(
            f"""
            UPDATE cleaning_operations
            SET previewed_at = ?
            WHERE dataset_id = ? AND dataset_version_id = ?
                AND status = 'proposed' AND id IN ({placeholders})
            """,
            [previewed_at, dataset_id, version_id, *operation_ids],
        )


def update_operation_status(
    database_path: DatabaseTarget, operation_id: str, status: str
) -> None:
    with connect(database_path) as connection:
        connection.execute(
            "UPDATE cleaning_operations SET status = ? WHERE id = ?",
            (status, operation_id),
        )


def commit_cleaned_version(
    database_path: DatabaseTarget,
    dataset: dict[str, Any],
    version: dict[str, Any],
    operation_updates: list[dict[str, Any]],
) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO dataset_versions (
                id, dataset_id, version_number, storage_filename,
                parent_version_id, change_summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version["id"],
                version["dataset_id"],
                version["version_number"],
                version["storage_filename"],
                version["parent_version_id"],
                json.dumps(version["change_summary"], allow_nan=False),
                version["created_at"],
            ),
        )
        dataset_update = connection.execute(
            """
            UPDATE datasets
            SET active_version = ?, row_count = ?, column_count = ?, schema_json = ?
            WHERE id = ? AND active_version = ?
            """,
            (
                version["version_number"],
                dataset["row_count"],
                dataset["column_count"],
                json.dumps(dataset["schema"], allow_nan=False),
                dataset["id"],
                dataset["active_version"],
            ),
        )
        if dataset_update.rowcount != 1:
            raise sqlite3.IntegrityError("Dataset active version changed.")
        for update in operation_updates:
            operation_update = connection.execute(
                """
                UPDATE cleaning_operations
                SET status = 'applied', rows_affected = ?, cells_affected = ?,
                    before_metrics_json = ?, after_metrics_json = ?, applied_at = ?
                WHERE id = ? AND dataset_id = ? AND status = 'approved'
                    AND dataset_version_id = ?
                """,
                (
                    update["rows_affected"],
                    update["cells_affected"],
                    json.dumps(update["before_metrics"], allow_nan=False),
                    json.dumps(update["after_metrics"], allow_nan=False),
                    version["created_at"],
                    update["id"],
                    version["dataset_id"],
                    version["parent_version_id"],
                ),
            )
            if operation_update.rowcount != 1:
                raise sqlite3.IntegrityError("Approved cleaning operation changed.")


def restore_version(
    database_path: DatabaseTarget,
    dataset: dict[str, Any],
    version: dict[str, Any],
    audit_operation: dict[str, Any],
) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO dataset_versions (
                id, dataset_id, version_number, storage_filename,
                parent_version_id, change_summary, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version["id"],
                version["dataset_id"],
                version["version_number"],
                version["storage_filename"],
                version["parent_version_id"],
                json.dumps(version["change_summary"], allow_nan=False),
                version["created_at"],
            ),
        )
        dataset_update = connection.execute(
            """
            UPDATE datasets
            SET active_version = ?, row_count = ?, column_count = ?, schema_json = ?
            WHERE id = ? AND active_version = ?
            """,
            (
                version["version_number"],
                dataset["row_count"],
                dataset["column_count"],
                json.dumps(dataset["schema"], allow_nan=False),
                dataset["id"],
                dataset["active_version"],
            ),
        )
        if dataset_update.rowcount != 1:
            raise sqlite3.IntegrityError("Dataset active version changed.")
        connection.execute(
            """
            INSERT INTO cleaning_operations (
                id, dataset_id, dataset_version_id, column_name,
                operation_type, parameters_json, status, rows_affected,
                cells_affected, before_metrics_json, after_metrics_json,
                created_at, applied_at
            ) VALUES (?, ?, ?, NULL, 'restore_original', ?, 'applied', ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_operation["id"],
                dataset["id"],
                version["id"],
                json.dumps(audit_operation["parameters"], allow_nan=False),
                audit_operation["rows_affected"],
                audit_operation["cells_affected"],
                json.dumps(audit_operation["before_metrics"], allow_nan=False),
                json.dumps(audit_operation["after_metrics"], allow_nan=False),
                version["created_at"],
                version["created_at"],
            ),
        )


def insert_analyst_history(
    database_path: DatabaseTarget, record: dict[str, Any]
) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO analyst_history (
                id, dataset_id, dataset_version_id, session_id, question,
                requested_mode, status, response_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["dataset_id"],
                record["dataset_version_id"],
                record.get("session_id"),
                record["question"],
                record["requested_mode"],
                record["status"],
                json.dumps(record["response"], allow_nan=False),
                record["created_at"],
            ),
        )
        if record.get("session_id"):
            connection.execute(
                "UPDATE analyst_sessions SET updated_at = ? WHERE id = ?",
                (record["created_at"], record["session_id"]),
            )


def create_analyst_session(
    database_path: DatabaseTarget,
    session_id: str,
    dataset_id: str,
    title: str,
    created_at: str,
) -> dict[str, Any]:
    with connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO analyst_sessions (id, dataset_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, dataset_id, title, created_at, created_at),
        )
    return {
        "id": session_id,
        "dataset_id": dataset_id,
        "title": title,
        "created_at": created_at,
        "updated_at": created_at,
    }


def list_analyst_sessions(
    database_path: DatabaseTarget, dataset_id: str, limit: int
) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT s.id, s.dataset_id, s.title, s.created_at, s.updated_at,
                COUNT(h.id) AS message_count
            FROM analyst_sessions s
            LEFT JOIN analyst_history h ON h.session_id = s.id
            WHERE s.dataset_id = ?
            GROUP BY s.id, s.dataset_id, s.title, s.created_at, s.updated_at
            ORDER BY s.updated_at DESC, s.id DESC
            LIMIT ?
            """,
            (dataset_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_analyst_session(
    database_path: DatabaseTarget, dataset_id: str, session_id: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT s.id, s.dataset_id, s.title, s.created_at, s.updated_at,
                (SELECT COUNT(*) FROM analyst_history h
                 WHERE h.session_id = s.id) AS message_count
            FROM analyst_sessions s
            WHERE s.dataset_id = ? AND s.id = ?
            """,
            (dataset_id, session_id),
        ).fetchone()
    return dict(row) if row else None


def list_analyst_session_messages(
    database_path: DatabaseTarget, dataset_id: str, session_id: str, limit: int
) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT h.id, h.dataset_version_id, h.question, h.requested_mode,
                h.status, h.response_json, h.created_at, v.version_number
            FROM analyst_history h
            JOIN dataset_versions v ON v.id = h.dataset_version_id
            WHERE h.dataset_id = ? AND h.session_id = ?
            ORDER BY h.created_at DESC, h.id DESC
            LIMIT ?
            """,
            (dataset_id, session_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def list_analyst_history(
    database_path: DatabaseTarget, dataset_id: str, limit: int
) -> list[dict[str, Any]]:
    with connect(database_path) as connection:
        if isinstance(database_path, str):
            query = """
                SELECT h.id, h.dataset_id, h.dataset_version_id, h.question,
                    h.requested_mode, h.status, h.created_at, v.version_number,
                    h.response_json::json ->> 'answer' AS answer,
                    h.response_json::json -> 'execution' ->> 'mode' AS execution_mode
                FROM analyst_history h
                JOIN dataset_versions v ON v.id = h.dataset_version_id
                WHERE h.dataset_id = ? AND h.session_id IS NULL
                ORDER BY h.created_at DESC, h.id DESC
                LIMIT ?
            """
        else:
            query = """
                SELECT h.id, h.dataset_id, h.dataset_version_id, h.question,
                    h.requested_mode, h.status, h.created_at, v.version_number,
                    json_extract(h.response_json, '$.answer') AS answer,
                    json_extract(h.response_json, '$.execution.mode') AS execution_mode
                FROM analyst_history h
                JOIN dataset_versions v ON v.id = h.dataset_version_id
                WHERE h.dataset_id = ? AND h.session_id IS NULL
                ORDER BY h.created_at DESC, h.id DESC
                LIMIT ?
            """
        rows = connection.execute(query, (dataset_id, limit)).fetchall()
    return [dict(row) for row in rows]


def get_analyst_history(
    database_path: DatabaseTarget, dataset_id: str, analysis_id: str
) -> dict[str, Any] | None:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, dataset_id, dataset_version_id, question, requested_mode,
                status, response_json, created_at
            FROM analyst_history
            WHERE dataset_id = ? AND id = ?
            """,
            (dataset_id, analysis_id),
        ).fetchone()
    return dict(row) if row else None


def prune_analyst_history(
    database_path: DatabaseTarget, cutoff: str
) -> tuple[int, int]:
    with connect(database_path) as connection:
        deleted_history = connection.execute(
            """
            DELETE FROM analyst_history
            WHERE created_at < ? OR session_id IN (
                SELECT id FROM analyst_sessions WHERE updated_at < ?
            )
            """,
            (cutoff, cutoff),
        ).rowcount
        deleted_sessions = connection.execute(
            "DELETE FROM analyst_sessions WHERE updated_at < ?", (cutoff,)
        ).rowcount
    return max(deleted_history, 0), max(deleted_sessions, 0)


def consume_rate_limit(
    database_path: DatabaseTarget,
    client_key: str,
    category: str,
    limit: int,
    window_seconds: int,
    current_time: float,
) -> int | None:
    window_start = int(current_time // window_seconds) * window_seconds
    with connect(database_path) as connection:
        row = connection.execute(
            """
            INSERT INTO rate_limit_buckets (
                client_key, category, window_start, request_count
            )
            VALUES (?, ?, ?, 1)
            ON CONFLICT(client_key, category) DO UPDATE SET
                window_start = excluded.window_start,
                request_count = CASE
                    WHEN rate_limit_buckets.window_start = excluded.window_start
                    THEN rate_limit_buckets.request_count + 1
                    ELSE 1
                END
            RETURNING request_count
            """,
            (client_key, category, window_start),
        ).fetchone()
        connection.execute(
            "DELETE FROM rate_limit_buckets WHERE window_start < ?",
            (window_start - window_seconds * 2,),
        )

    if row["request_count"] <= limit:
        return None
    return max(1, int(window_start + window_seconds - current_time + 0.999999))


def iso_now() -> str:
    return datetime.now(UTC).isoformat()
