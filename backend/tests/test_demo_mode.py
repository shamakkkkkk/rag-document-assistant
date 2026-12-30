"""The rules of the public demo: private libraries, locked settings, limits."""

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import config, dependencies
from app.dependencies import RateLimiter
from tests.conftest import upload, upload_together, wait_until_indexed

ALICE = {"X-Workspace-Id": "alice-0123456789abcdef"}
BOB = {"X-Workspace-Id": "bob-0123456789abcdef"}


def limit(monkeypatch, kind, per_minute, per_day=1000):
    limiters = RateLimiter(per_minute), RateLimiter(per_day, dependencies.DAY)
    monkeypatch.setitem(dependencies._limiters, kind, limiters)


@pytest.fixture
def demo(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    limit(monkeypatch, "question", 3)
    limit(monkeypatch, "upload", config.DEMO_MAX_DOCUMENTS + 5)
    return client


def test_visitors_cannot_see_or_touch_each_others_files(demo):
    doc = upload(demo, headers=ALICE).json()
    wait_until_indexed(demo, headers=ALICE)
    question = {"question": "What is the capital of France?"}
    assert demo.post("/api/chat", json=question, headers=ALICE).json()["status"] == "answered"

    assert demo.get("/api/documents", headers=BOB).json() == []
    assert demo.get("/api/stats", headers=BOB).json()["documents_total"] == 0
    assert demo.post("/api/chat", json=question, headers=BOB).json()["status"] == "no_documents"
    assert demo.post("/api/chat", json={**question, "document_ids": [doc["id"]]}, headers=BOB).json()["sources"] == []
    assert demo.post(f"/api/documents/{doc['id']}/index", headers=BOB).status_code == 404
    assert demo.delete(f"/api/documents/{doc['id']}", headers=BOB).status_code == 404
    assert upload(demo, headers=BOB).status_code == 201  # the same file is no duplicate for Bob


@pytest.mark.parametrize("headers", [{}, {"X-Workspace-Id": "short"}, {"X-Workspace-Id": "x" * 65}])
def test_requests_without_a_proper_id_are_refused(demo, headers):
    assert demo.get("/api/documents", headers=headers).status_code == 400


def test_settings_are_read_only(demo):
    assert demo.get("/api/settings").json()["read_only"] is True
    assert demo.put("/api/settings", json={"openai_chat_model": "broken"}).status_code == 403


def test_strangers_see_nothing_of_the_key(demo, monkeypatch):
    monkeypatch.setattr(config, "ENV_OPENAI_API_KEY", "sk-secret-0123456789wxyz")
    settings = demo.get("/api/settings")
    assert settings.json()["openai_api_key_set"] is True
    assert "wxyz" not in settings.text


def test_questions_are_limited_per_minute(demo):
    codes = [demo.post("/api/chat", json={"question": "q"}, headers=ALICE).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    response = demo.post("/api/chat/stream", json={"question": "q"}, headers=BOB)  # same address, other id
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0


def test_a_forged_address_does_not_lift_the_limit(demo, monkeypatch):
    """Visitors can send X-Forwarded-For themselves. What counts is the header of the host's proxy."""
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "CF-Connecting-IP")
    server = TestClient(ProxyHeadersMiddleware(demo.app, trusted_hosts="*"))  # like in the Dockerfile

    def ask(address, forged):
        headers = {**ALICE, "CF-Connecting-IP": address, "X-Forwarded-For": forged}
        return server.post("/api/chat", json={"question": "q"}, headers=headers).status_code

    assert [ask("198.51.100.1", f"203.0.113.{i}") for i in range(4)] == [200, 200, 200, 429]
    assert ask("198.51.100.2", "203.0.113.0") == 200  # another visitor


def test_all_visitors_together_are_limited_per_day(demo, monkeypatch):
    limit(monkeypatch, "question", per_minute=100, per_day=2)
    answers = [demo.post("/api/chat", json={"question": "q"}, headers=headers) for headers in (ALICE, BOB, ALICE)]
    assert [answer.status_code for answer in answers] == [200, 200, 429]
    assert "today" in answers[-1].json()["detail"]


def test_reading_a_file_again_counts_like_an_upload(demo, monkeypatch):
    limit(monkeypatch, "upload", per_minute=2)
    doc = upload(demo, headers=ALICE).json()
    codes = []
    for _ in range(2):
        wait_until_indexed(demo, headers=ALICE)
        codes.append(demo.post(f"/api/documents/{doc['id']}/index", headers=ALICE).status_code)
    assert codes == [200, 429]


def test_library_size_is_limited(demo):
    for i in range(config.DEMO_MAX_DOCUMENTS):
        assert upload(demo, f"{i}.txt", f"file {i}".encode(), headers=ALICE).status_code == 201
    assert upload(demo, "more.txt", b"one more", headers=ALICE).status_code == 409


def test_library_size_is_limited_for_uploads_at_the_same_time(demo, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MAX_DOCUMENTS", 2)
    files = [(f"{i}.txt", f"file {i}".encode()) for i in range(4)]
    assert upload_together(demo, monkeypatch, files, headers=ALICE) == [201, 201, 409, 409]


def test_very_long_files_are_refused(demo, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MAX_PASSAGES", 3)
    response = upload(demo, content=b"A sentence about geography. " * 200, headers=ALICE)
    assert response.status_code == 409 and "too long" in response.json()["detail"]


def test_old_files_are_deleted(demo, monkeypatch):
    upload(demo, headers=ALICE)
    wait_until_indexed(demo, headers=ALICE)
    monkeypatch.setattr(config, "DEMO_KEEP_DAYS", 0)
    upload(demo, headers=BOB)
    assert demo.get("/api/documents", headers=ALICE).json() == []


def test_a_normal_installation_has_no_limits(client):
    assert {client.post("/api/chat", json={"question": "q"}).status_code for _ in range(30)} == {200}
    upload(client, headers=ALICE)
    assert len(client.get("/api/documents", headers=BOB).json()) == 1  # one shared library


def test_rate_limiter_window():
    now = [0.0]
    limiter = RateLimiter(2, seconds=60, clock=lambda: now[0])
    assert [limiter.wait_time("a"), limiter.wait_time("a")] == [0, 0]
    now[0] = 20.0
    assert limiter.wait_time("a") == 40
    assert limiter.wait_time("b") == 0
    now[0] = 61.0
    assert limiter.wait_time("a") == 0
    assert set(limiter._requests) == {"a", "b"}
    now[0] = 500.0
    limiter.wait_time("c")
    assert set(limiter._requests) == {"c"}  # clients that left are forgotten
