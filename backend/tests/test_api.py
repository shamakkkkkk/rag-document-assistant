"""End-to-end API tests against a real Postgres + pgvector.
Providers are replaced by deterministic fakes, so no Ollama/OpenAI is needed.
Run: see README ("Testing")."""
import hashlib
import math
import os
import re

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set (needs Postgres+pgvector)"
)


def fake_embed(cfg, texts, kind="document"):
    vectors = []
    for text in texts:
        vec = [0.0] * 768
        for word in re.findall(r"[a-z]+", text.lower()):
            vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        vectors.append([x / norm for x in vec])
    return vectors


def fake_chat(cfg, system, user):
    return "The capital of France is Paris. [1]" if "Paris" in user else "NOT_FOUND"


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import providers

    mp = pytest.MonkeyPatch()
    mp.setattr(providers, "embed_texts", fake_embed)
    mp.setattr(providers, "chat_completion", fake_chat)
    mp.setattr(providers, "local_status", lambda cfg: (True, "Local AI is ready."))
    with TestClient(app) as c:
        for doc in c.get("/api/documents").json():
            c.delete(f"/api/documents/{doc['id']}")
        c.put("/api/settings", json={"provider": "local", "clear_openai_api_key": True})
        yield c
    mp.undo()


def upload(client, name="geo.txt", content=b"The capital of France is Paris. France is in Europe."):
    return client.post("/api/documents", files={"file": (name, content, "text/plain")})


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_chat_without_documents(client):
    body = client.post("/api/chat", json={"question": "anything?"}).json()
    assert body["status"] == "no_documents"


def test_rejects_bad_uploads(client):
    assert upload(client, "x.docx", b"abc").status_code == 400
    assert upload(client, "empty.txt", b"").status_code == 400


def test_upload_ask_not_found_delete(client):
    res = upload(client)
    assert res.status_code == 201
    doc = res.json()
    docs = client.get("/api/documents").json()
    assert docs[0]["id"] == doc["id"] and docs[0]["status"] == "ready" and docs[0]["chunk_count"] >= 1

    grounded = client.post("/api/chat", json={"question": "What is the capital of France?"}).json()
    assert grounded["status"] == "answered"
    assert "Paris" in grounded["answer"]
    assert "[1]" not in grounded["answer"]  # citation markers are internal
    assert grounded["sources"][0]["filename"] == "geo.txt"
    assert "score" not in grounded["sources"][0]

    missing = client.post("/api/chat", json={"question": "quantum chromodynamics lagrangian"}).json()
    assert missing["status"] == "not_found"
    assert missing["sources"] == []

    stats = client.get("/api/stats").json()
    assert stats["documents_ready"] == 1 and stats["chunks_total"] >= 1

    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get("/api/documents").json() == []
    assert client.get("/api/stats").json()["chunks_total"] == 0
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 404


def test_api_key_is_never_returned(client):
    secret = "sk-test-abcdefghijklmnop1234"
    res = client.put("/api/settings", json={"openai_api_key": secret})
    assert res.status_code == 200
    body = client.get("/api/settings")
    assert secret not in body.text
    assert body.json()["openai_api_key_set"] is True
    assert client.put("/api/settings", json={"clear_openai_api_key": True}).json()["openai_api_key_set"] is False


def test_openai_upload_requires_key(client):
    client.put("/api/settings", json={"provider": "openai"})
    try:
        assert upload(client).status_code == 400
    finally:
        client.put("/api/settings", json={"provider": "local"})


def test_settings_validation(client):
    assert client.put("/api/settings", json={"provider": "bogus"}).status_code == 400


def test_local_ai_is_not_configurable(client):
    before = client.get("/api/settings").json()
    after = client.put(
        "/api/settings",
        json={"ollama_base_url": "http://evil:1", "ollama_chat_model": "x", "ollama_embed_model": "y"},
    ).json()
    assert after["local_chat_model"] == before["local_chat_model"]
    assert after["local_embed_model"] == before["local_embed_model"]
    assert "ollama_base_url" not in after
    assert client.get("/api/settings/local-status").json()["ready"] is True


def test_stats_has_no_secrets_and_reports_provider(client):
    stats = client.get("/api/stats").json()
    assert stats["provider_ready"] is True
    assert stats["provider"] in ("local", "openai")
