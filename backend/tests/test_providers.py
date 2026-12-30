import asyncio
import json
from contextlib import aclosing
from dataclasses import replace

import httpx
import pytest

from app import config
from app.services import providers, pull_state
from app.services.providers import ProviderError
from app.services.settings_store import ProviderConfig
from tests.conftest import collect


def make_cfg(provider="local", key="", chat="gpt-4o-mini", embed="text-embedding-3-small"):
    return ProviderConfig(
        provider=provider,
        ollama_base_url=config.OLLAMA_BASE_URL,
        ollama_chat_model="llama3.2",
        ollama_embed_model="nomic-embed-text",
        openai_api_key=key,
        openai_chat_model=chat,
        openai_embed_model=embed,
    )


CLOUD = make_cfg("openai", key="sk-test")


@pytest.fixture
def server(monkeypatch):
    """Answers HTTP requests from a list of (status, headers, body) and records them."""

    class Server:
        def __init__(self):
            self.replies, self.requests = [], []

        def handle(self, request):
            self.requests.append((request.url.path, json.loads(request.content or b"{}")))
            status, headers, body = self.replies.pop(0)
            content = body if isinstance(body, str) else json.dumps(body)
            return httpx.Response(status, headers=headers, content=content.encode())

    fake = Server()
    transport = httpx.MockTransport(fake.handle)
    monkeypatch.setattr(providers, "_client", lambda timeout: httpx.Client(transport=transport))
    monkeypatch.setattr(providers, "_async_client", lambda timeout: httpx.AsyncClient(transport=transport))
    return fake


# ------------------------------------------------------------------ local AI


def test_has_model_matches_latest_tag():
    assert providers._has_model(["llama3.2:latest"], "llama3.2")
    assert providers._has_model(["llama3.2:3b"], "llama3.2:3b")
    assert not providers._has_model(["other:latest"], "llama3.2")


def test_local_status_downloading(monkeypatch):
    pull_state.reset()
    monkeypatch.setattr(providers, "_list_ollama_models", lambda cfg, timeout=15.0: ["nomic-embed-text:latest"])
    assert providers.local_status(make_cfg()) == (False, providers.LOCAL_DOWNLOADING)
    # Files can be indexed as soon as the small model is there.
    assert providers.local_status(make_cfg(), embedding_only=True)[0]


def test_local_status_ready_and_down(monkeypatch):
    monkeypatch.setattr(
        providers, "_list_ollama_models", lambda cfg, timeout=15.0: ["llama3.2:latest", "nomic-embed-text:latest"]
    )
    assert providers.local_status(make_cfg()) == (True, "Local AI is ready.")

    def down(cfg, timeout=15.0):
        raise ProviderError("x")

    monkeypatch.setattr(providers, "_list_ollama_models", down)
    assert providers.local_status(make_cfg()) == (False, providers.LOCAL_STARTING)


def test_download_progress_is_shown():
    pull_state.update(model="llama3.2", percent=42, error=None)
    assert "llama3.2 (42%)" in providers.downloading_message()
    pull_state.update(model=None, percent=None, error="no route")
    assert "could not download" in providers.downloading_message()
    pull_state.reset()


def test_local_answer_is_streamed(server):
    server.replies = [(200, {}, '{"message":{"content":"Pa"}}\n{"message":{"content":"ris"}}\n{"done":true}\n')]
    assert collect(providers.stream_chat(make_cfg(), "s", "u")) == ["Pa", "ris", ""]


def test_the_local_model_can_be_loaded_ahead_of_the_first_question(server):
    server.replies = [(200, {}, {"done": True}), (200, {}, '{"message": {"content": "Hi"}}\n')]
    providers.warm_up(make_cfg())
    collect(providers.stream_chat(make_cfg(), "system", "user"))
    (_, loaded), (_, asked) = server.requests
    assert loaded["model"] == asked["model"]
    assert loaded["options"]["num_ctx"] == asked["options"]["num_ctx"]  # otherwise Ollama loads it again
    providers.warm_up(CLOUD)
    assert len(server.requests) == 2


@pytest.mark.parametrize(
    "model, kind, sent",
    [
        ("embeddinggemma", "query", "task: search result | query: hello"),
        ("embeddinggemma:latest", "document", "title: none | text: hello"),
        ("nomic-embed-text", "query", "search_query: hello"),
        ("something-else", "query", "hello"),
    ],
)
def test_texts_are_labelled_the_way_the_search_model_expects(server, model, kind, sent):
    server.replies = [(200, {}, {"embeddings": [[0.0] * 768]})]
    providers.embed_texts(replace(make_cfg(), ollama_embed_model=model), ["hello"], kind)
    assert server.requests[0][1]["input"] == [sent]


def test_labels_work_for_cloud_models_too(server):
    server.replies = [(200, {}, {"data": [{"embedding": [1.0] * 3072}]})]
    [vector] = providers.embed_texts(replace(CLOUD, openai_embed_model="gemini-embedding-2"), ["hello"], "query")
    assert server.requests[0][1]["input"] == ["task: search result | query: hello"]
    assert len(vector) == 768


def test_local_out_of_memory_explains_what_to_do(server):
    server.replies = [(500, {}, {"error": "model requires more system memory (3.1 GiB) than is available"})]
    with pytest.raises(ProviderError, match="at least 5 GB"):
        collect(providers.stream_chat(make_cfg(), "s", "u"))


# ------------------------------------------------------------------ OpenAI-compatible API


def sse(*texts):
    events = [{"choices": [{"delta": {"content": text}}]} for text in texts]
    return "".join(f"data: {json.dumps(event)}\n\n" for event in [{"choices": []}, *events]) + "data: [DONE]\n\n"


def test_cloud_answer_is_streamed(server):
    server.replies = [(200, {}, sse("Pa", "ris"))]
    assert collect(providers.stream_chat(CLOUD, "s", "u")) == ["Pa", "ris"]
    path, payload = server.requests[0]
    assert path.endswith("/chat/completions") and payload["stream"] is True


def test_busy_cloud_is_asked_again(server, monkeypatch):
    monkeypatch.setattr(providers, "QUICK_RETRY", (0,))
    server.replies = [(503, {}, {}), (200, {}, sse("Paris"))]
    assert collect(providers.stream_chat(CLOUD, "s", "u")) == ["Paris"]


def test_leaving_an_answer_closes_the_connection(monkeypatch):
    class Body(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            while True:
                yield b'{"message":{"content":"and so on "}}\n'

        async def aclose(self):
            self.closed = True

    body = Body()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=body))
    monkeypatch.setattr(providers, "_async_client", lambda timeout: httpx.AsyncClient(transport=transport))

    async def read_one_piece():
        async with aclosing(providers.stream_chat(make_cfg(), "s", "u")) as pieces:
            return await anext(pieces)

    assert asyncio.run(read_one_piece()) == "and so on "
    assert body.closed


def test_rate_limit_waits_as_long_as_the_server_asks(server):
    vector = {"data": [{"index": 0, "embedding": [0.1] * 768}]}
    server.replies = [(429, {"retry-after": "20"}, {}), (503, {}, {}), (200, {}, vector)]
    waited = []
    vectors = providers.embed_texts(CLOUD, ["a"], retry_waits=(5, 15, 30), sleep=waited.append)
    assert len(vectors) == 1
    assert waited == [20, 15]


def test_nobody_waits_for_minutes_in_front_of_the_screen(server):
    server.replies = [(429, {"retry-after": "60"}, {}), (429, {"retry-after": "60"}, {})]
    with pytest.raises(ProviderError, match="rate limit"):
        providers.embed_texts(CLOUD, ["a"], "query", sleep=lambda seconds: pytest.fail("must not wait"))
    with pytest.raises(ProviderError, match="rate limit"):
        collect(providers.stream_chat(CLOUD, "s", "u"))
    assert len(server.requests) == 2


def test_no_retry_when_the_account_has_no_credit(server):
    server.replies = [(429, {}, {"error": {"code": "insufficient_quota", "message": "You exceeded your quota"}})]
    with pytest.raises(ProviderError, match="quota"):
        providers.embed_texts(CLOUD, ["a"], retry_waits=(5,), sleep=lambda s: pytest.fail("must not wait"))


def test_gemini_answers_are_understood(server, monkeypatch):
    monkeypatch.setattr(config, "CLOUD_NAME", "Google Gemini")
    gemini = make_cfg("openai", key="k", embed="gemini-embedding-001")
    # No "index", 3072 dimensions, and errors wrapped in a list.
    server.replies = [
        (200, {}, {"data": [{"embedding": [1.0] * 3072}, {"embedding": [2.0] * 3072}]}),
        (400, {}, [{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}]),
    ]
    vectors = providers.embed_texts(gemini, ["a", "b"])
    assert [len(vector) for vector in vectors] == [768, 768]
    assert abs(sum(x * x for x in vectors[0]) - 1.0) < 1e-9
    with pytest.raises(ProviderError, match="Google Gemini rejected the API key"):
        providers.embed_texts(gemini, ["a"])


def test_embeddings_are_returned_in_the_order_of_the_texts(server):
    data = [{"index": 1, "embedding": [1.0] * 768}, {"index": 0, "embedding": [0.0] * 768}]
    server.replies = [(200, {}, {"data": data})]
    first, second = providers.embed_texts(CLOUD, ["a", "b"])
    assert first[0] == 0.0 and second[0] == 1.0


def test_wrong_vector_size_is_rejected(server):
    server.replies = [(200, {}, {"data": [{"index": 0, "embedding": [0.0] * 1536}]})]
    with pytest.raises(ProviderError, match="1536"):
        providers.embed_texts(make_cfg("openai", key="k", embed="text-embedding-ada-002"), ["a"])


def test_missing_key_is_explained():
    ready, message = providers.provider_status(make_cfg("openai"))
    assert not ready and "no API key" in message
    with pytest.raises(ProviderError):
        collect(providers.stream_chat(make_cfg("openai"), "s", "u"))


# ------------------------------------------------------------------ connection test


def test_connection_checks_search_and_answers(fakes):
    result = providers.test_connection(make_cfg())
    assert not result["ok"]  # the service check really calls Ollama, which isn't there in tests
    assert [check["name"] for check in result["checks"]] == ["Local AI service"]
    result = providers.test_connection(CLOUD)
    assert result["ok"]
    assert [check["name"] for check in result["checks"]] == ["API key", "Embedding model", "Chat model"]


def test_connection_reports_the_failing_step(fakes, monkeypatch):
    async def broken(*args):
        raise ProviderError("quota used up")
        yield

    monkeypatch.setattr(providers, "stream_chat", broken)
    result = providers.test_connection(CLOUD)
    assert not result["ok"]
    assert result["checks"][-1] == {"name": "Chat model", "ok": False, "detail": "quota used up"}
