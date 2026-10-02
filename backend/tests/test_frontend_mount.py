from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_frontend


def test_frontend_is_served_and_api_routes_win(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hello app</h1>")
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    assert mount_frontend(app, tmp_path) is True
    client = TestClient(app)
    assert client.get("/api/ping").json() == {"ok": True}
    assert "hello app" in client.get("/").text


def test_missing_directory_is_ignored(tmp_path):
    assert mount_frontend(FastAPI(), tmp_path / "does-not-exist") is False
