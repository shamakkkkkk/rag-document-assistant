import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_frontend


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "static"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text('<meta property="og:image" content="/preview.png" /><h1>hello app</h1>')
    (root / "assets" / "app-123.js").write_text("run()")
    (root / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("secret")
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"ok": True}

    assert mount_frontend(app, root) is True
    return TestClient(app)


def test_frontend_is_served_and_api_routes_win(site):
    assert site.get("/api/ping").json() == {"ok": True}
    assert "hello app" in site.get("/").text
    assert site.get("/favicon.svg").text == "<svg/>"
    assert site.get("/assets/app-123.js").text == "run()"


@pytest.mark.parametrize("path", ["/documents", "/chat/abc", "/settings"])
def test_pages_can_be_reloaded(site, path):
    response = site.get(path)
    assert response.status_code == 200 and "hello app" in response.text


def test_unknown_api_addresses_are_not_pages(site):
    response = site.get("/api/nope")
    assert response.status_code == 404 and response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize(
    "path",
    ["/%00", "/assets/%00", "/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/assets/..%2f..%2fsecret.txt"],
)
def test_files_outside_the_site_are_not_served(site, path):
    assert "secret" not in site.get(path).text


def test_uptime_monitors_ask_with_head(site):
    assert site.head("/").status_code == 200
    assert site.head("/api/nope").status_code == 404


def test_caching(site):
    assert "immutable" in site.get("/assets/app-123.js").headers["cache-control"]
    assert site.get("/").headers["cache-control"] == "no-cache"  # a new version shows up at once


def test_link_preview_image_has_a_full_address(site):
    assert 'content="http://testserver/preview.png"' in site.get("/").text
    assert "<b>" not in site.get("/", headers={"host": 'x"/><b>'}).text


def test_missing_directory_is_ignored(tmp_path):
    assert mount_frontend(FastAPI(), tmp_path / "does-not-exist") is False
