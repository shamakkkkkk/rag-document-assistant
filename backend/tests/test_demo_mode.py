"""The rules of the public demo: private libraries, locked settings, limits."""

import pytest

from app import config, dependencies
from app.dependencies import RateLimiter
from tests.conftest import upload, wait_until_indexed

ALICE = {"X-Workspace-Id": "alice-0123456789abcdef"}
BOB = {"X-Workspace-Id": "bob-0123456789abcdef"}


@pytest.fixture
def demo(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setattr(
        dependencies, "_limiters", {"question": RateLimiter(3), "upload": RateLimiter(config.DEMO_MAX_DOCUMENTS + 5)}
    )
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


def test_questions_are_limited_per_minute(demo):
    codes = [demo.post("/api/chat", json={"question": "q"}, headers=ALICE).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    response = demo.post("/api/chat/stream", json={"question": "q"}, headers=BOB)  # same address, other id
    assert response.status_code == 429 and int(response.headers["retry-after"]) > 0


def test_library_size_is_limited(demo):
    for i in range(config.DEMO_MAX_DOCUMENTS):
        assert upload(demo, f"{i}.txt", f"file {i}".encode(), headers=ALICE).status_code == 201
    assert upload(demo, "more.txt", b"one more", headers=ALICE).status_code == 409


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
