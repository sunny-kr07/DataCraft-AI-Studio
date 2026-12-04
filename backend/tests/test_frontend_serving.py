from starlette.staticfiles import StaticFiles

from app import main


def test_frontend_shell_and_assets_are_public(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(
        "<!doctype html><title>DataCraft AI Studio</title>", encoding="utf-8"
    )
    (tmp_path / "assets" / "app.js").write_text(
        "globalThis.appReady = true", encoding="utf-8"
    )
    frontend_mount = next(
        route for route in main.app.routes if getattr(route, "name", None) == "frontend"
    )
    static_files = frontend_mount.app
    assert isinstance(static_files, StaticFiles)
    monkeypatch.setattr(static_files, "directory", tmp_path)
    monkeypatch.setattr(static_files, "all_directories", [tmp_path])
    data_dir = tmp_path / "runtime-data"
    monkeypatch.setattr(main, "DATA_DIR", data_dir)
    monkeypatch.setattr(main, "UPLOAD_DIR", data_dir / "uploads")
    monkeypatch.setattr(main, "DATABASE_PATH", data_dir / "test.sqlite3")

    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        shell = client.get("/")
        asset = client.get("/assets/app.js")

    assert shell.status_code == 200
    assert "DataCraft AI Studio" in shell.text
    assert asset.status_code == 200
    assert "appReady" in asset.text
    assert shell.headers["x-content-type-options"] == "nosniff"
    assert shell.headers["x-frame-options"] == "DENY"


def test_api_responses_include_browser_security_headers():
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
