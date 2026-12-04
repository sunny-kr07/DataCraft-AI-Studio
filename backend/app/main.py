from __future__ import annotations

import hashlib
import hmac
import ipaddress
import io
import json
import logging
import os
import re
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import pandas as pd
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.routing import Match

from app.auth import (
    create_token,
    hash_password,
    hash_token,
    normalize_email,
    verify_csrf_token,
    verify_password,
)
from app.analyst import (
    analyze_auto_question,
    analyze_question,
    analyze_sql_question,
    deterministic_tool_plan,
)
from app.analytics import analytics_summary, build_chart, detect_iqr_anomalies
from app.business_insights import build_business_insights
from app.llm_provider import (
    ProviderConfigurationError,
    ProviderError,
    create_provider_from_environment,
)
from app.profiling import dataframe_preview, profile_dataframe
from app.cleaning import ALLOWED_OPERATIONS, apply_operation, build_proposals
from app.csv_export import export_active_csv
from app.reports import build_pdf_report
from app.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    AuthUser,
    CleaningOperationResponse,
    CleaningPreviewRequest,
    CleaningPreviewResponse,
    CleaningProposalList,
    ChartRequest,
    ChartResponse,
    AnomalyRequest,
    AnomalyResponse,
    AnalystHistoryItem,
    AnalystHistoryList,
    AnalystRequest,
    AnalystResponse,
    AnalystSessionCreateRequest,
    AnalystSessionDetail,
    AnalystSessionList,
    AnalystSessionMessage,
    AnalystSession,
    BusinessInsightsExplainRequest,
    BusinessInsightsFollowupRequest,
    BusinessInsightsFollowupResponse,
    BusinessInsightsResponse,
    DatasetVersionList,
    DatasetVersionResponse,
    DatasetDeletionResponse,
    DatasetList,
    DatasetMetadata,
    HealthResponse,
    PreviewResponse,
    ProfileResponse,
)
from app.storage import (
    commit_cleaned_version,
    claim_unowned_datasets_for_designated_owner,
    consume_rate_limit,
    create_auth_session,
    create_analyst_session,
    create_user,
    delete_auth_session,
    delete_dataset as delete_dataset_records,
    get_dataset,
    get_auth_session,
    get_analyst_history,
    get_analyst_session,
    get_user_by_email,
    get_user_by_id,
    get_operation,
    get_operations,
    get_version,
    initialize,
    insert_dataset,
    insert_analyst_history,
    insert_operations,
    iso_now,
    list_datasets,
    list_analyst_history,
    list_analyst_session_messages,
    list_analyst_sessions,
    list_versions,
    mark_operations_previewed,
    prune_analyst_history,
    restore_version,
    STORAGE_ERRORS,
    update_operation_status,
)

APP_VERSION = "0.1.0"
LOGGER = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = int(os.getenv("INSIGHTAI_MAX_UPLOAD_BYTES", 20 * 1024 * 1024))
MAX_ROWS = int(os.getenv("INSIGHTAI_MAX_ROWS", 100_000))
MAX_COLUMNS = int(os.getenv("INSIGHTAI_MAX_COLUMNS", 200))
MAX_PREVIEW_LIMIT = 100
MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
RATE_LIMIT_WINDOW_SECONDS = int(
    os.getenv("INSIGHTAI_RATE_LIMIT_WINDOW_SECONDS", "60")
)
RATE_LIMIT_REQUESTS = int(os.getenv("INSIGHTAI_RATE_LIMIT_REQUESTS", "120"))
AI_RATE_LIMIT_REQUESTS = int(os.getenv("INSIGHTAI_AI_RATE_LIMIT_REQUESTS", "15"))
RATE_LIMIT_HASH_KEY = os.getenv("INSIGHTAI_RATE_LIMIT_HASH_KEY", "")
TRUSTED_PROXY_CIDR_VALUES = tuple(
    value.strip()
    for value in os.getenv("INSIGHTAI_TRUSTED_PROXY_CIDRS", "").split(",")
    if value.strip()
)
try:
    TRUSTED_PROXY_NETWORKS = tuple(
        ipaddress.ip_network(value, strict=False)
        for value in TRUSTED_PROXY_CIDR_VALUES
    )
except ValueError as exc:
    raise RuntimeError("INSIGHTAI_TRUSTED_PROXY_CIDRS contains an invalid CIDR.") from exc
ANALYST_HISTORY_RETENTION_DAYS = int(
    os.getenv("INSIGHTAI_HISTORY_RETENTION_DAYS", "0")
)
AUTH_SESSION_DAYS = 14
AUTH_COOKIE_NAME = "insightai_session"
CSRF_COOKIE_NAME = "insightai_csrf"
AUTH_COOKIE_SECURE = os.getenv("INSIGHTAI_COOKIE_SECURE", "false").casefold() == "true"
AUTH_RATE_LIMIT_REQUESTS = int(os.getenv("INSIGHTAI_AUTH_RATE_LIMIT_REQUESTS", "10"))
# Datasets created before accounts existed have no owner. Only the account with
# this email (if any) may claim them; unset means nobody auto-claims them, so
# open registration can never hand pre-auth data to an arbitrary first visitor.
LEGACY_OWNER_EMAIL = normalize_email(os.getenv("INSIGHTAI_LEGACY_OWNER_EMAIL", ""))
IS_PRODUCTION = os.getenv("INSIGHTAI_ENV", "development").casefold() == "production"
if IS_PRODUCTION:
    if not AUTH_COOKIE_SECURE:
        raise RuntimeError("INSIGHTAI_COOKIE_SECURE must be true in production.")
    if not RATE_LIMIT_HASH_KEY:
        raise RuntimeError(
            "INSIGHTAI_RATE_LIMIT_HASH_KEY must be configured in production."
        )
    if not TRUSTED_PROXY_NETWORKS:
        raise RuntimeError(
            "INSIGHTAI_TRUSTED_PROXY_CIDRS must contain the trusted ingress CIDRs "
            "in production."
        )
    if any(network.prefixlen == 0 for network in TRUSTED_PROXY_NETWORKS):
        raise RuntimeError(
            "INSIGHTAI_TRUSTED_PROXY_CIDRS cannot trust all IP addresses in production."
        )
elif not RATE_LIMIT_HASH_KEY:
    RATE_LIMIT_HASH_KEY = "local-development-only-rate-limit-key"
if min(
    RATE_LIMIT_WINDOW_SECONDS,
    RATE_LIMIT_REQUESTS,
    AI_RATE_LIMIT_REQUESTS,
    AUTH_RATE_LIMIT_REQUESTS,
) < 1:
    raise RuntimeError("Rate-limit settings must all be positive integers.")
if ANALYST_HISTORY_RETENTION_DAYS < 0:
    raise RuntimeError("INSIGHTAI_HISTORY_RETENTION_DAYS cannot be negative.")
PROJECT_ROOT = Path(__file__).resolve().parents[2]
configured_data_dir = Path(os.getenv("INSIGHTAI_DATA_DIR", "./data"))
DATA_DIR = (
    configured_data_dir
    if configured_data_dir.is_absolute()
    else PROJECT_ROOT / configured_data_dir
).resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
FRONTEND_DIR = Path(
    os.getenv("INSIGHTAI_FRONTEND_DIR", str(PROJECT_ROOT / "frontend" / "dist"))
).resolve()
configured_database_url = os.getenv("DATABASE_URL", "").strip()
if configured_database_url and not configured_database_url.startswith(
    ("postgresql://", "postgres://")
):
    raise RuntimeError("DATABASE_URL must be a PostgreSQL connection URL when set.")
DATABASE_PATH: Path | str = (
    configured_database_url or DATA_DIR / "insightai.sqlite3"
)

@asynccontextmanager
async def lifespan(_app: FastAPI):
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    initialize(DATABASE_PATH)
    if ANALYST_HISTORY_RETENTION_DAYS:
        cutoff = (
            datetime.now(UTC) - timedelta(days=ANALYST_HISTORY_RETENTION_DAYS)
        ).isoformat()
        deleted_history, deleted_sessions = prune_analyst_history(
            DATABASE_PATH, cutoff
        )
        if deleted_history or deleted_sessions:
            LOGGER.info(
                "Analyst retention cleanup: deleted_history=%s deleted_sessions=%s",
                deleted_history,
                deleted_sessions,
            )
    yield


app = FastAPI(
    title="DataCraft AI Studio API",
    version=APP_VERSION,
    description="Deterministic data ingestion, profiling, cleaning, and analytics API.",
    lifespan=lifespan,
)
DUMMY_PASSWORD_HASH = hash_password("invalid-account-password-never-used")


def _route_template(scope: dict[str, Any]) -> str:
    for route in app.router.routes:
        if route.matches(scope)[0] is Match.FULL:
            return getattr(route, "path", "/unmatched")
    return "/unmatched"


def _is_trusted_proxy(host: str | None) -> bool:
    if not host or not TRUSTED_PROXY_NETWORKS:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(
        address.version == network.version and address in network
        for network in TRUSTED_PROXY_NETWORKS
    )


def _resolve_client_host(
    peer_host: str | None,
    forwarded_for: str | None,
) -> str:
    peer = peer_host or "unknown"
    try:
        current = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not _is_trusted_proxy(str(current)) or not forwarded_for:
        return str(current)

    try:
        forwarded_chain = [
            ipaddress.ip_address(value.strip())
            for value in forwarded_for.split(",")
        ]
    except ValueError:
        return str(current)
    for forwarded_address in reversed(forwarded_chain):
        if not _is_trusted_proxy(str(current)):
            break
        current = forwarded_address
    return str(current)


@app.middleware("http")
async def add_request_id(request: Request, call_next: Any) -> Response:
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    started_at = time.perf_counter()
    peer_host = request.client.host if request.client else None
    client_host = _resolve_client_host(
        peer_host,
        request.headers.get("x-forwarded-for"),
    )
    is_auth_request = request.method == "POST" and request.url.path in {
        "/api/v1/auth/register",
        "/api/v1/auth/login",
    }
    is_ai_request = (
        request.method == "POST"
        and re.search(
            r"/datasets/[^/]+/(?:analyst|business-insights)(?:/|$)",
            request.url.path,
        )
        is not None
    )
    limit = (
        AUTH_RATE_LIMIT_REQUESTS
        if is_auth_request
        else AI_RATE_LIMIT_REQUESTS
        if is_ai_request
        else RATE_LIMIT_REQUESTS
    )
    rate_category = "auth" if is_auth_request else "ai" if is_ai_request else "general"
    client_key = hmac.new(
        RATE_LIMIT_HASH_KEY.encode("utf-8"),
        client_host.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    retry_after = consume_rate_limit(
        DATABASE_PATH,
        client_key,
        rate_category,
        limit,
        RATE_LIMIT_WINDOW_SECONDS,
        time.time(),
    )

    route_template = _route_template(request.scope)
    if retry_after is not None:
        response = JSONResponse(
            status_code=429,
            headers={
                "X-Request-ID": request_id,
                "Retry-After": str(retry_after),
            },
            content={
                "error": {
                    "code": "RATE_LIMITED",
                    "message": "Too many requests. Please retry after the indicated delay.",
                    "request_id": request_id,
                }
            },
        )
    else:
        public_paths = {
            "/api/v1/health",
            "/api/v1/auth/register",
            "/api/v1/auth/login",
        }
        is_frontend_request = request.method in {"GET", "HEAD"} and (
            request.url.path == "/"
            or request.url.path.startswith("/assets/")
            or request.url.path in {"/favicon.svg", "/icons.svg"}
        )
        if (
            request.method == "OPTIONS"
            or request.url.path in public_paths
            or is_frontend_request
        ):
            response = await call_next(request)
        else:
            raw_token = request.cookies.get(AUTH_COOKIE_NAME, "")
            session = (
                get_auth_session(
                    DATABASE_PATH,
                    hash_token(raw_token),
                    datetime.now(UTC).isoformat(),
                )
                if raw_token
                else None
            )
            if session is None:
                response = JSONResponse(
                    status_code=401,
                    headers={"X-Request-ID": request_id},
                    content={
                        "error": {
                            "code": "UNAUTHENTICATED",
                            "message": "Sign in to access this workspace.",
                            "request_id": request_id,
                        }
                    },
                )
            elif request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
                csrf_header = request.headers.get("x-csrf-token", "")
                if not verify_csrf_token(
                    csrf_cookie, csrf_header, session["csrf_hash"]
                ):
                    response = JSONResponse(
                        status_code=403,
                        headers={"X-Request-ID": request_id},
                        content={
                            "error": {
                                "code": "CSRF_REJECTED",
                                "message": "The request security token is missing or invalid. Refresh and retry.",
                                "request_id": request_id,
                            }
                        },
                    )
                else:
                    request.state.user_id = session["user_id"]
                    response = await _dispatch_authenticated_request(
                        request, call_next, session, request_id
                    )
            else:
                request.state.user_id = session["user_id"]
                response = await _dispatch_authenticated_request(
                    request, call_next, session, request_id
                )
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )
        if request.url.scheme == "https" or (
            _is_trusted_proxy(peer_host)
            and request.headers.get("x-forwarded-proto", "").casefold() == "https"
        ):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"

    LOGGER.info(
        json.dumps(
            {
                "event": "api_request",
                "request_id": request_id,
                "method": request.method,
                "route": route_template,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            },
            separators=(",", ":"),
        )
    )
    return response


async def _dispatch_authenticated_request(
    request: Request,
    call_next: Any,
    session: dict[str, Any],
    request_id: str,
) -> Response:
    request.state.user_id = session["user_id"]
    dataset_match = re.match(
        r"^/api/v1/datasets/([^/]+)(?:/|$)", request.url.path
    )
    if dataset_match:
        dataset = get_dataset(DATABASE_PATH, dataset_match.group(1))
        if dataset is None or dataset.get("owner_id") != session["user_id"]:
            return JSONResponse(
                status_code=404,
                headers={"X-Request-ID": request_id},
                content={
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "Dataset not found.",
                        "request_id": request_id,
                    }
                },
            )
    return await call_next(request)


allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "INSIGHTAI_CORS_ORIGINS", "http://localhost:5174"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def http_error_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    code = {
        400: "INVALID_REQUEST",
        404: "NOT_FOUND",
        413: "UPLOAD_TOO_LARGE",
        415: "UNSUPPORTED_FILE",
        422: "INVALID_DATA",
        409: "CONFLICT",
    }.get(exc.status_code, "REQUEST_FAILED")
    message = str(exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": request.state.request_id,
            }
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, _exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "INVALID_REQUEST",
                "message": "Request parameters are invalid.",
                "request_id": request.state.request_id,
            }
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = request.state.request_id
    LOGGER.error(
        "Unhandled API error: request_id=%s exception_type=%s",
        request_id,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        headers={"X-Request-ID": request_id},
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected server error occurred. Share the request ID with the administrator.",
                "request_id": request_id,
            }
        },
    )


@app.get("/api/v1/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=APP_VERSION)


def _auth_user_response(user: dict[str, Any]) -> AuthUser:
    return AuthUser(
        id=user["id"],
        email=user["email"],
        created_at=user.get("created_at", user.get("user_created_at")),
    )


def _start_auth_session(
    response: Response, user: dict[str, Any]
) -> AuthUser:
    now = datetime.now(UTC)
    expires_at = now + timedelta(days=AUTH_SESSION_DAYS)
    raw_session = create_token()
    csrf_token = create_token()
    create_auth_session(
        DATABASE_PATH,
        hash_token(raw_session),
        user["id"],
        hash_token(csrf_token),
        expires_at.isoformat(),
        now.isoformat(),
    )
    cookie_options = {
        "max_age": AUTH_SESSION_DAYS * 24 * 60 * 60,
        "secure": AUTH_COOKIE_SECURE,
        "samesite": "lax",
        "path": "/api/v1",
    }
    response.set_cookie(
        AUTH_COOKIE_NAME,
        raw_session,
        httponly=True,
        **cookie_options,
    )
    response.set_cookie(
        CSRF_COOKIE_NAME,
        csrf_token,
        httponly=False,
        max_age=cookie_options["max_age"],
        secure=cookie_options["secure"],
        samesite=cookie_options["samesite"],
        path="/",
    )
    return _auth_user_response(user)


def _claim_legacy_datasets_if_designated(user: dict[str, Any]) -> None:
    if not LEGACY_OWNER_EMAIL or normalize_email(user["email"]) != LEGACY_OWNER_EMAIL:
        return
    claimed = claim_unowned_datasets_for_designated_owner(
        DATABASE_PATH, user["id"]
    )
    if claimed:
        LOGGER.info(
            json.dumps(
                {"event": "legacy_datasets_claimed", "count": claimed},
                separators=(",", ":"),
            )
        )


@app.post("/api/v1/auth/register", response_model=AuthUser, status_code=201)
def register_account(
    request: AuthRegisterRequest, response: Response
) -> AuthUser:
    email = normalize_email(request.email)
    if get_user_by_email(DATABASE_PATH, email) is not None:
        raise HTTPException(409, "An account with that email already exists.")
    try:
        user = create_user(
            DATABASE_PATH,
            str(uuid.uuid4()),
            email,
            hash_password(request.password),
            iso_now(),
        )
    except STORAGE_ERRORS as exc:
        if get_user_by_email(DATABASE_PATH, email) is not None:
            raise HTTPException(
                409, "An account with that email already exists."
            ) from exc
        raise
    _claim_legacy_datasets_if_designated(user)
    return _start_auth_session(response, user)


@app.post("/api/v1/auth/login", response_model=AuthUser)
def login_account(request: AuthLoginRequest, response: Response) -> AuthUser:
    user = get_user_by_email(DATABASE_PATH, normalize_email(request.email))
    password_hash = user["password_hash"] if user else DUMMY_PASSWORD_HASH
    if not verify_password(request.password, password_hash) or user is None:
        raise HTTPException(401, "Email or password is incorrect.")
    _claim_legacy_datasets_if_designated(user)
    return _start_auth_session(response, user)


@app.get("/api/v1/auth/me", response_model=AuthUser)
def current_account(request: Request) -> AuthUser:
    user = get_user_by_id(DATABASE_PATH, request.state.user_id)
    if user is None:
        raise HTTPException(401, "Your account is no longer available. Sign in again.")
    return _auth_user_response(user)


@app.post("/api/v1/auth/logout")
def logout_account(request: Request, response: Response) -> dict[str, bool]:
    raw_token = request.cookies.get(AUTH_COOKIE_NAME, "")
    if raw_token:
        delete_auth_session(DATABASE_PATH, hash_token(raw_token))
    response.delete_cookie(
        AUTH_COOKIE_NAME, path="/api/v1", secure=AUTH_COOKIE_SECURE, httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        CSRF_COOKIE_NAME, path="/api/v1", secure=AUTH_COOKIE_SECURE, httponly=False,
        samesite="lax",
    )
    return {"logged_out": True}


def _read_dataset(data: bytes, file_type: str) -> pd.DataFrame:
    try:
        if file_type == "csv":
            if b"\x00" in data:
                raise HTTPException(422, "CSV contains binary or unsupported content.")
            try:
                data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise HTTPException(
                    422, "CSV must use UTF-8 encoding. Convert it and try again."
                ) from exc
            frame = pd.read_csv(io.BytesIO(data), nrows=MAX_ROWS + 1)
        else:
            if not zipfile.is_zipfile(io.BytesIO(data)):
                raise HTTPException(415, "The file is not a valid .xlsx workbook.")
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
                if (
                    len(names) > 10_000
                    or "[Content_Types].xml" not in names
                    or "xl/workbook.xml" not in names
                ):
                    raise HTTPException(415, "The file is not a valid .xlsx workbook.")
                expanded_size = sum(item.file_size for item in archive.infolist())
                if expanded_size > MAX_XLSX_UNCOMPRESSED_BYTES:
                    raise HTTPException(413, "Expanded Excel workbook exceeds the 100 MB limit.")
                if any(
                    item.file_size > 1_000_000
                    and item.file_size / max(item.compress_size, 1) > 100
                    for item in archive.infolist()
                ):
                    raise HTTPException(415, "Excel workbook compression ratio is unsafe.")
            frame = pd.read_excel(
                io.BytesIO(data), nrows=MAX_ROWS + 1, engine="openpyxl"
            )
    except HTTPException:
        raise
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError, OSError) as exc:
        raise HTTPException(
            422, "The file could not be parsed as a supported tabular dataset."
        ) from exc

    if frame.empty or len(frame.columns) == 0:
        raise HTTPException(422, "The uploaded file has no tabular data.")
    if len(frame) > MAX_ROWS:
        raise HTTPException(
            413, f"Datasets are limited to {MAX_ROWS:,} rows in this version."
        )
    if len(frame.columns) > MAX_COLUMNS:
        raise HTTPException(
            413, f"Datasets are limited to {MAX_COLUMNS} columns in this version."
        )
    if any(not str(column).strip() for column in frame.columns):
        raise HTTPException(422, "Every column must have a non-empty name.")
    return frame


def _dataset_response(dataset: dict[str, Any]) -> DatasetMetadata:
    return DatasetMetadata(
        id=dataset["id"],
        name=dataset["name"],
        original_filename=dataset["original_filename"],
        file_type=dataset["file_type"],
        size_bytes=dataset["size_bytes"],
        row_count=dataset["row_count"],
        column_count=dataset["column_count"],
        original_fingerprint=dataset["original_fingerprint"],
        active_version=dataset["active_version"],
        status=dataset["status"],
        created_at=dataset["created_at"],
    )


def _read_stored_frame(storage_filename: str, file_type: str) -> pd.DataFrame:
    file_path = UPLOAD_DIR / storage_filename
    try:
        if file_type == "csv":
            return pd.read_csv(file_path)
        return pd.read_excel(file_path, engine="openpyxl")
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        raise HTTPException(
            500, "The stored dataset could not be read. Contact the administrator."
        ) from exc


def _load_frame(dataset_id: str) -> tuple[dict[str, Any], pd.DataFrame]:
    dataset = get_dataset(DATABASE_PATH, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found.")
    version = get_version(DATABASE_PATH, dataset_id, dataset["active_version"])
    if version is None:
        raise HTTPException(500, "The active dataset version is unavailable.")
    frame = _read_stored_frame(version["storage_filename"], dataset["file_type"])
    return dataset, frame


def _operation_response(operation: dict[str, Any]) -> CleaningOperationResponse:
    return CleaningOperationResponse(
        id=operation["id"],
        dataset_version_id=operation["dataset_version_id"],
        operation_type=operation["operation_type"],
        column_name=operation["column_name"],
        parameters=json.loads(operation["parameters_json"]),
        status=operation["status"],
        rows_affected=operation["rows_affected"],
        cells_affected=operation["cells_affected"],
        before_metrics=(
            json.loads(operation["before_metrics_json"])
            if operation["before_metrics_json"]
            else None
        ),
        after_metrics=(
            json.loads(operation["after_metrics_json"])
            if operation["after_metrics_json"]
            else None
        ),
        created_at=operation["created_at"],
        applied_at=operation["applied_at"],
    )


def _current_version(dataset_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    dataset = get_dataset(DATABASE_PATH, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found.")
    version = get_version(DATABASE_PATH, dataset_id, dataset["active_version"])
    if version is None:
        raise HTTPException(500, "The active dataset version is unavailable.")
    return dataset, version


def _cleaning_file_path(storage_filename: str) -> Path:
    path = (UPLOAD_DIR / storage_filename).resolve()
    if path.parent != UPLOAD_DIR.resolve():
        raise HTTPException(500, "Stored dataset path is invalid.")
    return path


def _write_version(frame: pd.DataFrame, file_type: str, path: Path) -> None:
    temporary_path = path.with_name(f".{path.name}.tmp")
    try:
        if file_type == "csv":
            frame.to_csv(temporary_path, index=False, lineterminator="\n")
        else:
            frame.to_excel(temporary_path, index=False, engine="openpyxl")
        os.replace(temporary_path, path)
    except (OSError, ValueError, TypeError) as exc:
        temporary_path.unlink(missing_ok=True)
        raise HTTPException(500, "The cleaned dataset version could not be stored.") from exc


@app.post("/api/v1/datasets", response_model=DatasetMetadata, status_code=201)
async def upload_dataset(
    request: Request,
    file: Annotated[UploadFile, File(description="CSV or Excel (.xlsx) dataset")],
) -> DatasetMetadata:
    original_filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(original_filename).suffix.casefold()
    file_type = {".csv": "csv", ".xlsx": "xlsx"}.get(suffix)
    if file_type is None:
        raise HTTPException(415, "Only .csv and .xlsx files are supported.")
    allowed_content_types = (
        {
            "text/csv",
            "application/csv",
            "application/vnd.ms-excel",
            "text/plain",
            "application/octet-stream",
        }
        if file_type == "csv"
        else {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
        }
    )
    if file.content_type and file.content_type.casefold() not in allowed_content_types:
        raise HTTPException(415, "The file content type does not match a supported format.")

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    if not data:
        raise HTTPException(422, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"Upload exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.")

    frame = _read_dataset(data, file_type)
    profile = profile_dataframe(frame)
    dataset_id = str(uuid.uuid4())
    storage_filename = f"{dataset_id}.{file_type}"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_path = UPLOAD_DIR / storage_filename
    temporary_path = UPLOAD_DIR / f".{dataset_id}.upload"
    dataset = {
        "id": dataset_id,
        "owner_id": request.state.user_id,
        "name": Path(original_filename).stem[:120] or "Untitled dataset",
        "original_filename": original_filename[:255],
        "file_type": file_type,
        "storage_filename": storage_filename,
        "size_bytes": len(data),
        "row_count": profile["row_count"],
        "column_count": profile["column_count"],
        "schema": profile["columns"],
        "original_fingerprint": hashlib.sha256(data).hexdigest(),
        "created_at": iso_now(),
        "version_id": str(uuid.uuid4()),
    }

    try:
        temporary_path.write_bytes(data)
        os.replace(temporary_path, file_path)
        insert_dataset(DATABASE_PATH, dataset)
    except (OSError, *STORAGE_ERRORS) as exc:
        temporary_path.unlink(missing_ok=True)
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            500, "Dataset storage failed. Please retry the upload."
        ) from exc
    return _dataset_response({**dataset, "active_version": 1, "status": "ready"})


@app.get("/api/v1/datasets", response_model=DatasetList)
def datasets(request: Request) -> DatasetList:
    return DatasetList(
        datasets=[
            _dataset_response(item)
            for item in list_datasets(DATABASE_PATH, request.state.user_id)
        ]
    )


@app.get("/api/v1/datasets/{dataset_id}", response_model=DatasetMetadata)
def dataset(dataset_id: str) -> DatasetMetadata:
    item = get_dataset(DATABASE_PATH, dataset_id)
    if item is None:
        raise HTTPException(404, "Dataset not found.")
    return _dataset_response(item)


def _restore_staged_dataset_files(
    staging_dir: Path,
    staged_files: list[tuple[Path, Path]],
    dataset_id: str,
    failure_context: str,
) -> bool:
    restored = True
    for original_path, staged_path in reversed(staged_files):
        try:
            os.replace(staged_path, original_path)
        except OSError:
            restored = False
            LOGGER.exception(
                "Could not restore staged dataset file %s for dataset %s during %s",
                original_path.name,
                dataset_id,
                failure_context,
            )
    try:
        staging_dir.rmdir()
    except OSError:
        restored = False
        LOGGER.exception(
            "Could not remove dataset staging directory for dataset %s during %s",
            dataset_id,
            failure_context,
        )
    return restored


@app.delete(
    "/api/v1/datasets/{dataset_id}",
    response_model=DatasetDeletionResponse,
)
def remove_dataset(dataset_id: str) -> DatasetDeletionResponse:
    item = get_dataset(DATABASE_PATH, dataset_id)
    if item is None:
        raise HTTPException(404, "Dataset not found.")
    versions = list_versions(DATABASE_PATH, dataset_id)
    filenames = [item["storage_filename"]] + [
        version["storage_filename"] for version in versions
    ]
    paths = [_cleaning_file_path(filename) for filename in dict.fromkeys(filenames)]

    staging_dir = UPLOAD_DIR / f".delete-{uuid.uuid4()}"
    try:
        staging_dir.mkdir(mode=0o700)
    except OSError as exc:
        raise HTTPException(
            500, "Dataset files could not be staged for deletion."
        ) from exc

    staged_files: list[tuple[Path, Path]] = []
    try:
        for path in paths:
            if path.exists():
                staged_path = staging_dir / path.name
                os.replace(path, staged_path)
                staged_files.append((path, staged_path))
    except OSError as exc:
        restored = _restore_staged_dataset_files(
            staging_dir, staged_files, dataset_id, "staging failure"
        )
        message = (
            "Dataset file staging failed and rollback was incomplete. Contact the administrator."
            if not restored
            else "Dataset files could not be staged for deletion."
        )
        raise HTTPException(500, message) from exc

    try:
        deleted_filenames = delete_dataset_records(DATABASE_PATH, dataset_id)
    except STORAGE_ERRORS as exc:
        restored = _restore_staged_dataset_files(
            staging_dir, staged_files, dataset_id, "metadata failure"
        )
        message = (
            "Dataset metadata deletion failed and file rollback was incomplete. Contact the administrator."
            if not restored
            else "Dataset records could not be deleted. The dataset was restored."
        )
        raise HTTPException(500, message) from exc

    if deleted_filenames is None:
        restored = _restore_staged_dataset_files(
            staging_dir, staged_files, dataset_id, "concurrent deletion"
        )
        if not restored:
            raise HTTPException(
                500,
                "The dataset disappeared during deletion and file rollback was incomplete. Contact the administrator.",
            )
        raise HTTPException(404, "Dataset not found.")

    failed_cleanup: list[Path] = []
    for _, path in staged_files:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            failed_cleanup.append(path)
            LOGGER.error(
                "Could not remove stored dataset file %s for dataset %s",
                path.name,
                dataset_id,
            )
    try:
        staging_dir.rmdir()
    except OSError:
        failed_cleanup.append(staging_dir)
        LOGGER.exception("Could not remove dataset staging directory for dataset %s", dataset_id)
    if failed_cleanup:
        LOGGER.error(
            "Dataset metadata deleted but %d stored file(s) or staging directories remain for dataset %s",
            len(failed_cleanup),
            dataset_id,
        )
        raise HTTPException(
            500,
            "Dataset records were deleted, but stored files could not all be removed. Contact the administrator for cleanup.",
        )
    return DatasetDeletionResponse(id=dataset_id, deleted=True)


@app.get(
    "/api/v1/datasets/{dataset_id}/preview", response_model=PreviewResponse
)
def preview(
    dataset_id: str,
    limit: Annotated[int, Query(ge=1, le=MAX_PREVIEW_LIMIT)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return dataframe_preview(frame, limit, offset)


@app.get("/api/v1/datasets/{dataset_id}/profile", response_model=ProfileResponse)
def profile(dataset_id: str) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return profile_dataframe(frame)


@app.get("/api/v1/datasets/{dataset_id}/analytics")
def dataset_analytics(dataset_id: str) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return analytics_summary(frame)


@app.post(
    "/api/v1/datasets/{dataset_id}/charts",
    response_model=ChartResponse,
)
def dataset_chart(dataset_id: str, request: ChartRequest) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return build_chart(
        frame,
        request.chart_type,
        request.x_column,
        request.y_column,
        request.aggregation,
        request.max_points,
        request.filter_column,
        request.filter_value,
    )


@app.post(
    "/api/v1/datasets/{dataset_id}/anomalies",
    response_model=AnomalyResponse,
)
def dataset_anomalies(
    dataset_id: str, request: AnomalyRequest
) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return detect_iqr_anomalies(frame, request.columns)


@app.get(
    "/api/v1/datasets/{dataset_id}/business-insights",
    response_model=BusinessInsightsResponse,
)
def dataset_business_insights(dataset_id: str) -> dict[str, Any]:
    _, frame = _load_frame(dataset_id)
    return build_business_insights(frame)


def _use_deterministic_insight_explanations(
    insights: dict[str, Any], provider_warning: str
) -> dict[str, Any]:
    for insight in insights["insights"]:
        insight["explanation"] = insight["summary"]
        if insight["category"] == "anomaly":
            insight["recommendation"] = (
                "Review the flagged source rows before deciding whether any value "
                "needs correction."
            )
        elif insight["category"] == "quality":
            insight["recommendation"] = (
                "Inspect the affected fields and verify any cleanup using a preview "
                "before applying changes."
            )
        else:
            insight["recommendation"] = (
                "Review the source fields and validate this pattern against relevant "
                "business context before acting."
            )
    insights["narrative_generated"] = False
    insights["narrative_source"] = "deterministic"
    insights["provider_warning"] = (
        f"{provider_warning} Deterministic interpretations are shown instead."
    )
    insights["limitations"].append(
        "AI-generated explanations are unavailable; displayed interpretations "
        "repeat computed findings and are not model-generated."
    )
    return insights


@app.post(
    "/api/v1/datasets/{dataset_id}/business-insights/explanations",
    response_model=BusinessInsightsResponse,
)
def explain_dataset_business_insights(
    dataset_id: str, request: BusinessInsightsExplainRequest
) -> dict[str, Any]:
    if not request.provider_data_consent:
        raise HTTPException(
            400,
            "Consent is required to send computed aggregate findings to the AI provider.",
        )
    _, frame = _load_frame(dataset_id)
    insights = build_business_insights(frame)
    try:
        provider = create_provider_from_environment()
        narratives = provider.explain_business_insights(insights["insights"])
    except ProviderConfigurationError as exc:
        return _use_deterministic_insight_explanations(insights, str(exc))
    except ProviderError as exc:
        return _use_deterministic_insight_explanations(insights, str(exc))
    narratives_by_id = {narrative.insight_id: narrative for narrative in narratives}
    for insight in insights["insights"]:
        narrative = narratives_by_id[insight["id"]]
        insight["explanation"] = narrative.explanation
        insight["recommendation"] = narrative.recommendation
        insight["evidence_ids"] = narrative.evidence_ids
    insights["narrative_generated"] = True
    insights["narrative_source"] = "gemini"
    insights["provider_warning"] = None
    return insights


@app.post(
    "/api/v1/datasets/{dataset_id}/business-insights/follow-up",
    response_model=BusinessInsightsFollowupResponse,
)
def follow_up_dataset_business_insights(
    dataset_id: str, request: BusinessInsightsFollowupRequest
) -> BusinessInsightsFollowupResponse:
    if not request.provider_data_consent:
        raise HTTPException(
            400,
            "Consent is required to send the follow-up question and computed aggregate findings to the AI provider.",
        )
    _, frame = _load_frame(dataset_id)
    insights = build_business_insights(frame)["insights"]
    try:
        provider = create_provider_from_environment()
        answer = provider.answer_business_insight_followup(
            request.question, insights
        )
    except ProviderConfigurationError as exc:
        provider_warning = str(exc)
        answer = None
    except ProviderError as exc:
        provider_warning = str(exc)
        answer = None
    else:
        provider_warning = None
    if answer is not None:
        return BusinessInsightsFollowupResponse(
            answer=answer.answer,
            evidence_ids=answer.evidence_ids,
            source="gemini",
        )

    ignored_words = {
        "about", "after", "and", "are", "based", "can", "cause", "causes",
        "could", "data", "dataset", "did", "does", "explain", "explains",
        "findings", "for", "from", "how", "insight", "insights", "into",
        "is", "of", "on", "or", "should", "show", "tell", "that", "the",
        "this", "was", "were", "what", "when", "where", "which", "who",
        "why", "with", "would",
    }
    question_words = {
        word.casefold()
        for word in re.findall(r"[a-zA-Z0-9_]+", request.question)
        if len(word) > 2 and word.casefold() not in ignored_words
    }
    relevant = [
        insight
        for insight in insights
        if question_words
        & {
            word.casefold()
            for word in re.findall(
                r"[a-zA-Z0-9_]+",
                " ".join(
                    [insight["title"], insight["summary"], *insight["source_columns"]]
                ),
            )
            if len(word) > 2 and word.casefold() not in ignored_words
        }
    ]
    if relevant:
        cited_insights = relevant[:3]
        evidence_ids = [
            evidence_id
            for insight in cited_insights
            for evidence_id in insight["evidence_ids"]
        ][:10]
        findings = " ".join(
            f"{insight['title']}: {insight['summary']}"
            for insight in cited_insights
        )
        followup_answer = (
            f"Computed findings: {findings} These describe patterns in the data "
            "and do not establish their causes."
        )
    else:
        evidence_ids = []
        followup_answer = (
            "The available computed findings do not establish the cause or answer "
            "that question."
        )
    return BusinessInsightsFollowupResponse(
        answer=followup_answer,
        evidence_ids=evidence_ids,
        source="deterministic",
        provider_warning=(
            f"{provider_warning} This answer only summarizes matching computed "
            "findings."
        ),
    )


@app.post(
    "/api/v1/datasets/{dataset_id}/analyst",
    response_model=AnalystResponse,
)
def dataset_analyst(
    dataset_id: str, request: AnalystRequest
) -> dict[str, Any]:
    dataset, frame = _load_frame(dataset_id)
    session_id = str(request.session_id) if request.session_id else None
    session = None
    conversation_context: list[dict[str, str]] = []
    if session_id:
        session = get_analyst_session(DATABASE_PATH, dataset_id, session_id)
        if session is None:
            raise HTTPException(404, "Analyst session not found for this dataset.")
        for message in list_analyst_session_messages(
            DATABASE_PATH, dataset_id, session_id, 5
        ):
            saved_response = json.loads(message["response_json"])
            prior_answer = str(saved_response.get("answer", ""))[:800]
            if message["version_number"] != dataset["active_version"]:
                prior_answer = (
                    f"[Answer from dataset version {message['version_number']}] "
                    f"{prior_answer}"
                )
            conversation_context.append(
                {
                    "question": str(message["question"])[:500],
                    "answer": prior_answer,
                }
            )
    local_plan = deterministic_tool_plan(frame, request.question)
    if not request.provider_data_consent and local_plan is None:
        raise HTTPException(
            400,
            "Consent is required because this question needs AI planning. Send the "
            "question and column names/types to the AI provider, or ask a supported "
            "local question such as a row count, named-column summary, aggregate, "
            "grouped aggregate, or correlation.",
        )
    if request.provider_data_consent:
        try:
            provider = create_provider_from_environment()
        except ProviderConfigurationError:
            provider = None
    else:
        provider = None
    try:
        if request.mode == "sql":
            analysis = analyze_sql_question(
                frame, request.question, provider, context=conversation_context
            )
        elif request.mode == "auto":
            analysis = analyze_auto_question(
                frame, request.question, provider, context=conversation_context
            )
        else:
            analysis = analyze_question(
                frame,
                request.question,
                provider,
                local_first=False,
                context=conversation_context,
            )
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc

    analysis["session_id"] = session_id
    if request.save_history or session_id:
        version = get_version(DATABASE_PATH, dataset_id, dataset["active_version"])
        if version is None:
            raise HTTPException(409, "The active dataset version is unavailable.")
        analysis_id = str(uuid.uuid4())
        created_at = iso_now()
        analysis.update(
            {
                "analysis_id": analysis_id,
                "history_saved": True,
                "created_at": created_at,
                "dataset_version": version["version_number"],
            }
        )
        try:
            insert_analyst_history(
                DATABASE_PATH,
                {
                    "id": analysis_id,
                    "dataset_id": dataset_id,
                    "dataset_version_id": version["id"],
                    "session_id": session_id,
                    "question": request.question,
                    "requested_mode": request.mode,
                    "status": analysis["status"],
                    "response": analysis,
                    "created_at": created_at,
                },
            )
        except STORAGE_ERRORS:
            analysis.update(
                {"analysis_id": None, "history_saved": False, "created_at": None}
            )
            analysis["warnings"].append(
                "The analysis succeeded but could not be saved to local history."
            )
    return analysis


@app.get(
    "/api/v1/datasets/{dataset_id}/analyst/sessions",
    response_model=AnalystSessionList,
)
def dataset_analyst_sessions(
    dataset_id: str, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> AnalystSessionList:
    if get_dataset(DATABASE_PATH, dataset_id) is None:
        raise HTTPException(404, "Dataset not found.")
    rows = list_analyst_sessions(DATABASE_PATH, dataset_id, limit)
    return AnalystSessionList(sessions=[AnalystSession(**row) for row in rows])


@app.post(
    "/api/v1/datasets/{dataset_id}/analyst/sessions",
    response_model=AnalystSession,
    status_code=201,
)
def create_dataset_analyst_session(
    dataset_id: str, request: AnalystSessionCreateRequest
) -> AnalystSession:
    if get_dataset(DATABASE_PATH, dataset_id) is None:
        raise HTTPException(404, "Dataset not found.")
    created_at = iso_now()
    session = create_analyst_session(
        DATABASE_PATH,
        str(uuid.uuid4()),
        dataset_id,
        request.title,
        created_at,
    )
    return AnalystSession(**session)


@app.get(
    "/api/v1/datasets/{dataset_id}/analyst/sessions/{session_id}",
    response_model=AnalystSessionDetail,
)
def get_dataset_analyst_session(
    dataset_id: str, session_id: str
) -> AnalystSessionDetail:
    session = get_analyst_session(DATABASE_PATH, dataset_id, session_id)
    if session is None:
        raise HTTPException(404, "Analyst session not found for this dataset.")
    messages = []
    for row in list_analyst_session_messages(
        DATABASE_PATH, dataset_id, session_id, 100
    ):
        response = json.loads(row["response_json"])
        response["session_id"] = session_id
        response.setdefault("dataset_version", row["version_number"])
        messages.append(
            AnalystSessionMessage(
                id=row["id"],
                question=row["question"],
                requested_mode=row["requested_mode"],
                status=row["status"],
                response=AnalystResponse(**response),
                dataset_version=row["version_number"],
                created_at=row["created_at"],
            )
        )
    return AnalystSessionDetail(**session, messages=messages)


@app.get(
    "/api/v1/datasets/{dataset_id}/analyst/history",
    response_model=AnalystHistoryList,
)
def dataset_analyst_history(
    dataset_id: str, limit: Annotated[int, Query(ge=1, le=50)] = 20
) -> AnalystHistoryList:
    if get_dataset(DATABASE_PATH, dataset_id) is None:
        raise HTTPException(404, "Dataset not found.")
    rows = list_analyst_history(DATABASE_PATH, dataset_id, limit)
    return AnalystHistoryList(
        analyses=[
            AnalystHistoryItem(
                id=row["id"],
                question=row["question"],
                requested_mode=row["requested_mode"],
                status=row["status"],
                answer=row["answer"],
                execution_mode=row["execution_mode"],
                dataset_version_id=row["dataset_version_id"],
                dataset_version=row["version_number"],
                created_at=row["created_at"],
            )
            for row in rows
        ]
    )


@app.get(
    "/api/v1/datasets/{dataset_id}/analyst/history/{analysis_id}",
    response_model=AnalystResponse,
)
def get_dataset_analyst_history(
    dataset_id: str, analysis_id: str
) -> dict[str, Any]:
    if get_dataset(DATABASE_PATH, dataset_id) is None:
        raise HTTPException(404, "Dataset not found.")
    row = get_analyst_history(DATABASE_PATH, dataset_id, analysis_id)
    if row is None:
        raise HTTPException(404, "Analysis history entry not found.")
    return json.loads(row["response_json"])


@app.get("/api/v1/datasets/{dataset_id}/download")
def download_original(dataset_id: str) -> Any:
    item = get_dataset(DATABASE_PATH, dataset_id)
    if item is None:
        raise HTTPException(404, "Dataset not found.")
    file_path = UPLOAD_DIR / item["storage_filename"]
    if not file_path.is_file():
        raise HTTPException(404, "The original dataset file is no longer available.")
    from fastapi.responses import FileResponse

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", item["original_filename"])
    return FileResponse(
        file_path,
        filename=safe_name,
        media_type=(
            "text/csv" if item["file_type"] == "csv"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


@app.get("/api/v1/datasets/{dataset_id}/export.csv")
def export_cleaned_csv(dataset_id: str) -> Response:
    dataset, frame = _load_frame(dataset_id)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", dataset["name"]).strip("._")
    filename = f"{safe_name or 'dataset'}-v{dataset['active_version']}-active.csv"
    return Response(
        content=export_active_csv(frame),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/datasets/{dataset_id}/report.pdf")
def download_analysis_report(
    dataset_id: str, version: Annotated[int | None, Query(ge=1)] = None
) -> Response:
    dataset = get_dataset(DATABASE_PATH, dataset_id)
    if dataset is None:
        raise HTTPException(404, "Dataset not found.")
    report_version = version if version is not None else dataset["active_version"]
    stored_version = get_version(DATABASE_PATH, dataset_id, report_version)
    if stored_version is None:
        raise HTTPException(404, "Dataset version not found.")
    frame = _read_stored_frame(stored_version["storage_filename"], dataset["file_type"])
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", dataset["name"]).strip("._")
    filename = f"{safe_name or 'dataset'}-v{report_version}-report.pdf"
    return Response(
        content=build_pdf_report(
            dataset["name"], report_version, frame
        ),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get(
    "/api/v1/datasets/{dataset_id}/versions", response_model=DatasetVersionList
)
def dataset_versions(dataset_id: str) -> DatasetVersionList:
    dataset, _ = _current_version(dataset_id)
    versions = [
        DatasetVersionResponse(
            id=version["id"],
            version_number=version["version_number"],
            parent_version_id=version["parent_version_id"],
            change_summary=json.loads(version["change_summary"]),
            created_at=version["created_at"],
            is_active=version["version_number"] == dataset["active_version"],
        )
        for version in list_versions(DATABASE_PATH, dataset_id)
    ]
    return DatasetVersionList(versions=versions)


@app.post(
    "/api/v1/datasets/{dataset_id}/cleaning/proposals",
    response_model=CleaningProposalList,
)
def cleaning_proposals(dataset_id: str) -> CleaningProposalList:
    dataset, version = _current_version(dataset_id)
    current_operations = get_operations(DATABASE_PATH, dataset_id, version["id"])
    outstanding = [
        operation
        for operation in current_operations
        if operation["status"] in {"proposed", "approved"}
    ]
    if outstanding:
        return CleaningProposalList(
            proposals=[_operation_response(operation) for operation in outstanding]
        )

    _, frame = _load_frame(dataset_id)
    proposals = build_proposals(frame)
    created_at = iso_now()
    operations = [
        {
            "id": str(uuid.uuid4()),
            "dataset_id": dataset["id"],
            "dataset_version_id": version["id"],
            **proposal,
            "created_at": created_at,
        }
        for proposal in proposals
        if proposal["operation_type"] in ALLOWED_OPERATIONS
    ]
    if operations:
        insert_operations(DATABASE_PATH, operations)
    return CleaningProposalList(
        proposals=[_operation_response(operation) for operation in get_operations(
            DATABASE_PATH, dataset_id, version["id"]
        ) if operation["status"] == "proposed"]
    )


@app.post(
    "/api/v1/datasets/{dataset_id}/cleaning/preview",
    response_model=CleaningPreviewResponse,
)
def cleaning_preview(
    dataset_id: str, request: CleaningPreviewRequest
) -> CleaningPreviewResponse:
    dataset, version = _current_version(dataset_id)
    if len(set(request.operation_ids)) != len(request.operation_ids):
        raise HTTPException(422, "Each cleaning operation can only be selected once.")
    operations_by_id = {
        operation["id"]: operation
        for operation in get_operations(DATABASE_PATH, dataset_id, version["id"])
    }
    selected = []
    for operation_id in request.operation_ids:
        operation = operations_by_id.get(operation_id)
        if operation is None:
            raise HTTPException(404, "Cleaning proposal not found for this dataset version.")
        if operation["status"] not in {"proposed", "approved"}:
            raise HTTPException(409, "Only proposed or approved changes can be previewed.")
        selected.append(operation)

    _, frame = _load_frame(dataset_id)
    before_profile = profile_dataframe(frame)
    before_rows = dataframe_preview(frame, 5, 0)["rows"]
    rows_affected = 0
    cells_affected = 0
    try:
        for operation in selected:
            parameters = json.loads(operation["parameters_json"])
            frame, affected_rows, affected_cells = apply_operation(
                frame,
                operation["operation_type"],
                operation["column_name"],
                parameters,
            )
            rows_affected += affected_rows
            cells_affected += affected_cells
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    mark_operations_previewed(
        DATABASE_PATH,
        dataset_id,
        version["id"],
        request.operation_ids,
        iso_now(),
    )
    return CleaningPreviewResponse(
        before=before_profile,
        after=profile_dataframe(frame),
        before_rows=before_rows,
        after_rows=dataframe_preview(frame, 5, 0)["rows"],
        operations=[_operation_response(operation) for operation in selected],
        rows_affected=rows_affected,
        cells_affected=cells_affected,
    )


@app.post(
    "/api/v1/datasets/{dataset_id}/cleaning/operations/{operation_id}/approve",
    response_model=CleaningOperationResponse,
)
def approve_cleaning_operation(
    dataset_id: str, operation_id: str
) -> CleaningOperationResponse:
    _, version = _current_version(dataset_id)
    operation = get_operation(DATABASE_PATH, dataset_id, operation_id)
    if operation is None or operation["dataset_version_id"] != version["id"]:
        raise HTTPException(404, "Cleaning proposal not found for the active version.")
    if operation["status"] == "approved":
        return _operation_response(operation)
    if operation["status"] != "proposed":
        raise HTTPException(409, "Only proposed changes can be approved.")
    if operation["previewed_at"] is None:
        raise HTTPException(409, "Preview the impact before approving this change.")
    update_operation_status(DATABASE_PATH, operation_id, "approved")
    operation["status"] = "approved"
    return _operation_response(operation)


@app.post(
    "/api/v1/datasets/{dataset_id}/cleaning/operations/{operation_id}/reject",
    response_model=CleaningOperationResponse,
)
def reject_cleaning_operation(
    dataset_id: str, operation_id: str
) -> CleaningOperationResponse:
    _, version = _current_version(dataset_id)
    operation = get_operation(DATABASE_PATH, dataset_id, operation_id)
    if operation is None or operation["dataset_version_id"] != version["id"]:
        raise HTTPException(404, "Cleaning proposal not found for the active version.")
    if operation["status"] == "rejected":
        return _operation_response(operation)
    if operation["status"] != "proposed":
        raise HTTPException(409, "Only proposed changes can be rejected.")
    update_operation_status(DATABASE_PATH, operation_id, "rejected")
    operation["status"] = "rejected"
    return _operation_response(operation)


@app.post(
    "/api/v1/datasets/{dataset_id}/cleaning/apply",
    response_model=DatasetMetadata,
)
def apply_approved_cleaning(dataset_id: str) -> DatasetMetadata:
    dataset, source_version = _current_version(dataset_id)
    approved = [
        operation
        for operation in get_operations(DATABASE_PATH, dataset_id, source_version["id"])
        if operation["status"] == "approved"
    ]
    if not approved:
        raise HTTPException(409, "Approve at least one cleaning change before applying.")

    _, frame = _load_frame(dataset_id)
    before_profile = profile_dataframe(frame)
    updates = []
    for operation in approved:
        try:
            frame, rows_affected, cells_affected = apply_operation(
                frame,
                operation["operation_type"],
                operation["column_name"],
                json.loads(operation["parameters_json"]),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        updates.append(
            {
                "id": operation["id"],
                "rows_affected": rows_affected,
                "cells_affected": cells_affected,
                "before_metrics": before_profile,
                "after_metrics": profile_dataframe(frame),
            }
        )

    after_profile = profile_dataframe(frame)
    version_number = dataset["active_version"] + 1
    version_id = str(uuid.uuid4())
    extension = dataset["file_type"]
    storage_filename = f"{dataset_id}-v{version_number}-{version_id}.{extension}"
    output_path = _cleaning_file_path(storage_filename)
    _write_version(frame, extension, output_path)
    timestamp = iso_now()
    version = {
        "id": version_id,
        "dataset_id": dataset_id,
        "version_number": version_number,
        "storage_filename": storage_filename,
        "parent_version_id": source_version["id"],
        "change_summary": {
            "operation": "cleaning",
            "operations": [operation["operation_type"] for operation in approved],
            "rows_before": before_profile["row_count"],
            "rows_after": after_profile["row_count"],
            "columns": after_profile["columns"],
        },
        "created_at": timestamp,
    }
    updated_dataset = {
        **dataset,
        "row_count": after_profile["row_count"],
        "column_count": after_profile["column_count"],
        "schema": after_profile["columns"],
    }
    try:
        commit_cleaned_version(DATABASE_PATH, updated_dataset, version, updates)
    except STORAGE_ERRORS as exc:
        output_path.unlink(missing_ok=True)
        raise HTTPException(
            409, "The dataset changed while applying these proposals. Refresh and retry."
        ) from exc
    return _dataset_response(
        {**updated_dataset, "active_version": version_number, "status": "ready"}
    )


@app.get(
    "/api/v1/datasets/{dataset_id}/cleaning/log",
    response_model=CleaningProposalList,
)
def cleaning_log(dataset_id: str) -> CleaningProposalList:
    _current_version(dataset_id)
    return CleaningProposalList(
        proposals=[
            _operation_response(operation)
            for operation in get_operations(DATABASE_PATH, dataset_id)
        ]
    )


@app.post(
    "/api/v1/datasets/{dataset_id}/restore-original",
    response_model=DatasetMetadata,
)
def restore_original(dataset_id: str) -> DatasetMetadata:
    dataset, source_version = _current_version(dataset_id)
    original_version = get_version(DATABASE_PATH, dataset_id, 1)
    if original_version is None:
        raise HTTPException(500, "The original dataset version is unavailable.")
    before_frame = _read_stored_frame(
        source_version["storage_filename"], dataset["file_type"]
    )
    after_frame = _read_stored_frame(
        original_version["storage_filename"], dataset["file_type"]
    )
    before_profile = profile_dataframe(before_frame)
    after_profile = profile_dataframe(after_frame)
    version_number = dataset["active_version"] + 1
    version_id = str(uuid.uuid4())
    storage_filename = (
        f"{dataset_id}-v{version_number}-{version_id}.{dataset['file_type']}"
    )
    output_path = _cleaning_file_path(storage_filename)
    try:
        output_path.write_bytes(
            _cleaning_file_path(original_version["storage_filename"]).read_bytes()
        )
    except OSError as exc:
        output_path.unlink(missing_ok=True)
        raise HTTPException(500, "The original dataset copy could not be restored.") from exc
    timestamp = iso_now()
    version = {
        "id": version_id,
        "dataset_id": dataset_id,
        "version_number": version_number,
        "storage_filename": storage_filename,
        "parent_version_id": source_version["id"],
        "change_summary": {
            "operation": "restore_original",
            "restored_from_version": 1,
            "rows_before": before_profile["row_count"],
            "rows_after": after_profile["row_count"],
            "columns": after_profile["columns"],
        },
        "created_at": timestamp,
    }
    restored_dataset = {
        **dataset,
        "row_count": after_profile["row_count"],
        "column_count": after_profile["column_count"],
        "schema": after_profile["columns"],
    }
    audit_operation = {
        "id": str(uuid.uuid4()),
        "parameters": {
            "restored_from_version": 1,
            "previous_active_version": dataset["active_version"],
        },
        "rows_affected": None,
        "cells_affected": None,
        "before_metrics": before_profile,
        "after_metrics": after_profile,
    }
    try:
        restore_version(
            DATABASE_PATH, restored_dataset, version, audit_operation
        )
    except STORAGE_ERRORS as exc:
        output_path.unlink(missing_ok=True)
        raise HTTPException(409, "The dataset changed while restoring. Refresh and retry.") from exc
    return _dataset_response(
        {**restored_dataset, "active_version": version_number, "status": "ready"}
    )


app.mount(
    "/",
    StaticFiles(directory=str(FRONTEND_DIR), html=True, check_dir=False),
    name="frontend",
)
