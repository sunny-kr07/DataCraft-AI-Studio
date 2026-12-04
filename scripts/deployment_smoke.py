#!/usr/bin/env python3
"""Read-only HTTP smoke checks for the deployed DataCraft AI Studio frontend/API."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

REQUEST_TIMEOUT_SECONDS = 8
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


class SmokeCheckError(Exception):
    pass


def _read_url(url: str) -> tuple[bytes, str, dict[str, str]]:
    try:
        with urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise SmokeCheckError(f"returned HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "")
            headers = {
                name.casefold(): value for name, value in response.headers.items()
            }
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        raise SmokeCheckError(f"returned HTTP {exc.code}") from exc
    except (TimeoutError, URLError) as exc:
        raise SmokeCheckError("could not connect or timed out") from exc

    if len(body) > MAX_RESPONSE_BYTES:
        raise SmokeCheckError("response exceeded the 5 MiB smoke-check limit")
    return body, content_type, headers


def _read_json(url: str) -> dict[str, object]:
    body, content_type, _headers = _read_url(url)
    if "application/json" not in content_type:
        raise SmokeCheckError("did not return JSON")
    try:
        result = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SmokeCheckError("returned invalid JSON") from exc
    if not isinstance(result, dict):
        raise SmokeCheckError("returned an unexpected JSON shape")
    return result


def _run_check(name: str, check: Callable[[], None]) -> bool:
    try:
        check()
    except SmokeCheckError as exc:
        print(f"FAIL {name}: {exc}")
        return False
    print(f"PASS {name}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run read-only HTTP smoke checks through the DataCraft AI Studio frontend."
    )
    parser.add_argument(
        "--base-url",
        default=os.getenv("INSIGHTAI_SMOKE_URL", "http://127.0.0.1:5174"),
        help="Frontend origin (default: http://127.0.0.1:5174).",
    )
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")
    api_base = f"{base_url}/api/v1"
    passed = True

    def check_frontend() -> None:
        body, content_type, headers = _read_url(base_url)
        if "text/html" not in content_type:
            raise SmokeCheckError("did not return HTML")
        if b"<title>DataCraft AI Studio" not in body or b'id="root"' not in body:
            raise SmokeCheckError("DataCraft AI Studio app shell markers are missing")
        if any(
            server in headers.get("server", "").casefold()
            for server in ("nginx", "uvicorn")
        ):
            expected_headers = {
                "x-content-type-options": "nosniff",
                "x-frame-options": "DENY",
                "referrer-policy": "strict-origin-when-cross-origin",
                "permissions-policy": (
                    "camera=(), microphone=(), geolocation=()"
                ),
            }
            if any(headers.get(name) != value for name, value in expected_headers.items()):
                raise SmokeCheckError(
                    "Browser security headers are missing or incorrect"
                )

    def check_health() -> None:
        payload = _read_json(f"{api_base}/health")
        if payload.get("status") != "ok" or not isinstance(
            payload.get("version"), str
        ):
            raise SmokeCheckError("health response has an unexpected shape")

    def check_dataset_list() -> None:
        try:
            with urlopen(
                f"{api_base}/datasets", timeout=REQUEST_TIMEOUT_SECONDS
            ) as response:
                if response.status != 401:
                    raise SmokeCheckError(
                        "dataset list should require an authenticated session"
                    )
        except HTTPError as exc:
            if exc.code != 401:
                raise SmokeCheckError(
                    f"dataset list returned unexpected HTTP {exc.code}"
                ) from exc
        except (TimeoutError, URLError) as exc:
            raise SmokeCheckError(
                "dataset list endpoint could not connect or timed out"
            ) from exc

    passed &= _run_check("frontend app shell", check_frontend)
    passed &= _run_check("frontend-to-API health proxy", check_health)
    passed &= _run_check("dataset list authentication", check_dataset_list)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
