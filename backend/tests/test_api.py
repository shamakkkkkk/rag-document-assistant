"""End-to-end API tests against a real Postgres + pgvector (see conftest.py)."""

import asyncio
import json

import pytest

from app import config
from app.main import app
from app.services import library, providers
from tests.conftest import upload, upload_together, wait_until_indexed


def ask(client, question, **extra):
    return client.post("/api/chat", json={"question": question, **extra}).json()


def stream(client, question, **extra):
    response = client.post("/api/chat/stream", json={"question": question, **extra})
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line.removeprefix("data: ")) for line in response.text.split("\n\n") if line]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.head("/api/health").status_code == 200  # the way many uptime monitors ask


def test_loading_the_model_ahead_never_fails(client):
    assert client.post("/api/warm-up").status_code == 204  # there is no Ollama in the tests


def test_chat_without_documents(client):
    assert ask(client, "anything?")["status"] == "no_documents"
    assert client.post("/api/chat", json={"question": "   "}).status_code == 400


def test_broken_characters_are_dropped(client):
    """Half an emoji is left over when JavaScript cuts a text in the wrong place."""
    upload(client)
    wait_until_indexed(client)
    is_json = {"content-type": "application/json"}
    body = r'{"question": "Capital of France?\ud83d", "history": [{"question": "\udc00", "answer": "\ud83d\u0000"}]}'
    for path in ("/api/chat", "/api/chat/stream"):
        response = client.post(path, content=body, headers=is_json)
        assert response.status_code == 200 and "Paris" in response.text
    body = r'{"openai_chat_model": "gpt\u0000\ud83d-x"}'
    assert client.put("/api/settings", content=body, headers=is_json).json()["openai_chat_model"] == "gpt-x"


def test_upload_ask_not_found_delete(client):
    res = upload(client)
    assert res.status_code == 201
    (doc,) = wait_until_indexed(client)
    assert doc["id"] == res.json()["id"] and doc["status"] == "ready" and doc["chunk_count"] == 1

    grounded = ask(client, "What is the capital of France?")
    assert grounded["status"] == "answered"
    assert grounded["answer"] == "The capital of France is Paris. [1]"
    (source,) = grounded["sources"]
    assert source["filename"] == "geo.txt" and source["number"] == 1
    assert [source["text"][a:b] for a, b in source["quotes"]] == ["The capital of France is Paris."]

    missing = ask(client, "quantum chromodynamics lagrangian")
    assert missing["status"] == "not_found" and missing["sources"] == []

    stats = client.get("/api/stats").json()
    assert stats["documents_ready"] == stats["searchable_documents"] == stats["chunks_total"] == 1

    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get("/api/documents").json() == []
    assert client.get("/api/stats").json()["chunks_total"] == 0
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 404


def test_streamed_answer_equals_the_complete_one(client):
    upload(client)
    wait_until_indexed(client)
    events = stream(client, "What is the capital of France?")
    assert [e["type"] for e in events if e["type"] != "delta"] == ["status", "status", "source", "done"]
    assert "".join(e["text"] for e in events if e["type"] == "delta") == events[-1]["answer"]
    done = {key: value for key, value in events[-1].items() if key != "type"}
    assert done == ask(client, "What is the capital of France?")


def test_errors_reach_the_reader_of_a_stream(client, monkeypatch):
    upload(client)
    wait_until_indexed(client)

    async def out_of_quota(*args):
        raise providers.ProviderError("The quota is used up.")
        yield

    monkeypatch.setattr(providers, "stream_chat", out_of_quota)
    assert stream(client, "What is the capital of France?")[-1] == {"type": "error", "message": "The quota is used up."}
    assert client.post("/api/chat", json={"question": "What is the capital of France?"}).status_code == 502

    monkeypatch.setattr(providers, "stream_chat", lambda *args: 1 / 0)
    last = stream(client, "What is the capital of France?")[-1]
    assert last["type"] == "error" and "division" not in last["message"]


def test_the_model_stops_when_the_reader_leaves(client, monkeypatch):
    upload(client)
    wait_until_indexed(client)
    stopped = []

    async def endless(*args):
        try:
            while True:
                yield "Paris is the capital of France. "
                await asyncio.sleep(0.01)
        finally:
            stopped.append(True)

    monkeypatch.setattr(providers, "stream_chat", endless)
    body = json.dumps({"question": "What is the capital of France?"}).encode()

    async def leave_after_the_first_words():
        messages = [{"type": "http.request", "body": body}]
        first_words = asyncio.Event()

        async def receive():
            if messages:
                return messages.pop()
            await first_words.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if b'"delta"' in message.get("body", b""):
                first_words.set()

        headers = [(b"content-type", b"application/json")]
        path = "/api/chat/stream"
        scope = {"type": "http", "method": "POST", "path": path, "headers": headers, "query_string": b""}
        await asyncio.wait_for(app(scope, receive, send), timeout=5)

    asyncio.run(leave_after_the_first_words())
    assert stopped == [True]


def test_follow_up_uses_the_conversation(client):
    upload(client)
    wait_until_indexed(client)
    assert ask(client, "And its main city?")["status"] == "not_found"
    history = [{"question": "Where is France?", "answer": "In Europe. [1]"}]
    events = stream(client, "And its main city?", history=history)
    assert events[1]["query"] == "What is the capital of France?"
    assert events[-1]["status"] == "answered"


def test_search_can_be_limited_to_documents(client):
    paris = upload(client).json()["id"]
    other = upload(client, "other.txt", b"The capital of France is Paris, says this file as well.").json()["id"]
    wait_until_indexed(client)
    for document_id in (paris, other):
        answer = ask(client, "capital of France", document_ids=[document_id])
        assert {source["document_id"] for source in answer["sources"]} == {document_id}
    assert ask(client, "capital of France", document_ids=[999])["status"] == "no_documents"


# ------------------------------------------------------------------ uploads


@pytest.mark.parametrize(
    "name, content, code",
    [
        ("x.docx", b"abc", 415),
        ("empty.txt", b"", 422),
        ("blank.txt", b"  \n ", 422),
        ("broken.pdf", b"not a pdf", 422),
    ],
)
def test_bad_files_are_refused_with_a_reason(client, name, content, code):
    response = upload(client, name, content)
    assert response.status_code == code and response.json()["detail"]
    assert client.get("/api/documents").json() == []  # nothing is left behind


def test_large_files_are_refused(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)
    assert upload(client).status_code == 413


def test_large_requests_are_refused_while_they_arrive(client):
    response = client.post("/api/documents", content=b"x", headers={"content-length": str(10**9)})
    assert response.status_code == 413
    endless = (b"x" * 1024 * 1024 for _ in range(config.MAX_UPLOAD_MB + 2))  # doesn't say how long it is
    response = client.post(
        "/api/documents", content=endless, headers={"content-type": "multipart/form-data; boundary=x"}
    )
    assert response.status_code == 413


def test_the_same_file_is_not_indexed_twice(client):
    upload(client, "first.txt")
    again = upload(client, "second.txt")
    assert again.status_code == 409 and "first.txt" in again.json()["detail"]


def test_the_same_file_uploaded_twice_at_once(client, monkeypatch):
    assert upload_together(client, monkeypatch, [("a.txt", b"same text"), ("b.txt", b"same text")]) == [201, 409]
    assert len(client.get("/api/documents").json()) == 1


def test_strange_file_names(client):
    assert upload(client, "n" * 600 + ".txt", b"long name").status_code == 201
    assert library.safe_filename("C:\\files\\re\x00port.PDF") == "report.PDF"
    assert library.safe_filename("../../etc/passwd.txt") == "passwd.txt"
    assert len(library.safe_filename("n" * 600 + ".txt")) == 200


def test_samples_can_be_added_with_one_click(client):
    samples = client.get("/api/samples").json()
    assert samples
    for sample in samples:
        assert client.post(f"/api/samples/{sample['id']}").status_code == 201
        assert 1 <= len(sample["questions"]) <= 4
    assert {doc["status"] for doc in wait_until_indexed(client)} == {"ready"}
    assert client.post("/api/samples/../../main").status_code == 404
    assert client.post("/api/samples/nope").status_code == 404


# ------------------------------------------------------------------ settings


def test_api_key_is_never_returned(client):
    secret = "sk-test-abcdefghijklmnop1234"
    assert client.put("/api/settings", json={"openai_api_key": secret}).status_code == 200
    body = client.get("/api/settings")
    assert secret not in body.text
    assert body.json()["openai_api_key_set"] is True
    assert client.put("/api/settings", json={"clear_openai_api_key": True}).json()["openai_api_key_set"] is False


def test_cloud_upload_requires_key(client):
    client.put("/api/settings", json={"provider": "openai"})
    response = upload(client)
    assert response.status_code == 503 and "API key" in response.json()["detail"]


def test_settings_validation(client):
    assert client.put("/api/settings", json={"provider": "bogus"}).status_code == 400
    assert client.put("/api/settings", json={"openai_chat_model": " "}).status_code == 400
    assert client.put("/api/settings", json={"openai_chat_model": "m" * 200}).status_code == 422


def test_local_ai_is_not_configurable(client):
    before = client.get("/api/settings").json()
    after = client.put(
        "/api/settings",
        json={"ollama_base_url": "http://evil:1", "ollama_chat_model": "x", "ollama_embed_model": "y"},
    ).json()
    assert after == before


def test_local_ai_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(config, "LOCAL_AI_ENABLED", False)
    assert client.get("/api/settings").json()["provider"] == "openai"
    assert client.put("/api/settings", json={"provider": "local"}).status_code == 400
