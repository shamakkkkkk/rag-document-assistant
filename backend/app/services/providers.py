"""LLM + embedding providers: local Ollama (managed by docker compose) and any OpenAI-compatible API.

Plain HTTP via httpx: two providers and three calls don't need an SDK or a framework. Answers are
read asynchronously, because they take long and may be cancelled. The other requests are short.
"""

import asyncio
import json
import logging
import math
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx

from app import config
from app.config import EMBED_DIM
from app.services import pull_state
from app.services.settings_store import ProviderConfig

log = logging.getLogger(__name__)

LOCAL_STARTING = "The local AI is starting. This can take a minute."
LOCAL_DOWNLOADING = "The local AI is downloading its models. This happens once, on the first start."
# Texts sent per embedding request. Small batches show progress and stay within free-plan limits.
EMBED_BATCH = {"local": 16, "openai": 32}
# Search models are trained with a label in front of each text: (for passages, for questions).
EMBED_LABELS = {
    "embeddinggemma": ("title: none | text: ", "task: search result | query: "),
    "nomic-embed-text": ("search_document: ", "search_query: "),
    "gemini-embedding-2": ("title: none | text: ", "task: search result | query: "),
}
# Longest answer of the local model, in tokens. Stops a small model that starts repeating itself.
LOCAL_MAX_ANSWER = 700
LOCAL_CONTEXT = 4096  # tokens for the passages, the question and the answer

RETRY_STATUS = {429, 500, 502, 503, 504}
QUICK_RETRY = (1, 2, 4)  # someone is waiting for the answer
LONGEST_QUICK_PAUSE = 10  # if the server wants a longer one, saying so is better than silence


class ProviderError(Exception):
    """A provider problem with a message that is safe and useful to show to the user."""


# --------------------------------------------------------------------------- HTTP helpers


def _timeout(read: float) -> httpx.Timeout:
    return httpx.Timeout(read, connect=min(10.0, read))


def _client(read_timeout: float) -> httpx.Client:
    return httpx.Client(timeout=_timeout(read_timeout))


def _async_client(read_timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_timeout(read_timeout))


def _error_body(resp: httpx.Response) -> dict:
    """The "error" object of a failed response. Gemini wraps it in a list, Ollama sends a string."""
    try:
        body = resp.json()
        if isinstance(body, list):
            body = body[0]
        error = body.get("error")
        return error if isinstance(error, dict) else {"message": str(error or "")}
    except Exception:
        return {"message": resp.text}


def _retry_after(resp: httpx.Response) -> float:
    try:
        return min(float(resp.headers.get("retry-after", 0)), 120)
    except ValueError:
        return 0


def _pause(resp: httpx.Response, wait: float | None, quick: bool) -> float | None:
    """Seconds until a failed request should be repeated: `wait`, or more if the server asks for it.
    None if the request worked, repeating it can't help or, when it has to be quick, takes too long."""
    if wait is None or resp.status_code not in RETRY_STATUS or _error_body(resp).get("code") == "insufficient_quota":
        return None
    wait = max(wait, _retry_after(resp))
    if quick and wait > LONGEST_QUICK_PAUSE:
        return None
    log.info("%s answered %d, trying again in %.0fs", resp.url.host, resp.status_code, wait)
    return wait


@asynccontextmanager
async def _stream(
    url: str,
    payload: dict,
    read_timeout: float,
    headers: dict[str, str] | None = None,
    waits: tuple[float, ...] = (),
) -> AsyncIterator[httpx.Response]:
    """POST and hand over the response while it is still arriving. Leaving the block early closes the
    connection, and that is what makes the model stop."""
    async with _async_client(read_timeout) as client:
        for wait in (*waits, None):
            async with client.stream("POST", url, json=payload, headers=headers) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                pause = _pause(resp, wait, quick=True)
                if pause is None:
                    yield resp
                    return
            await asyncio.sleep(pause)


# --------------------------------------------------------------------------- Ollama (local)


def downloading_message() -> str:
    state = pull_state.snapshot()
    if state["error"]:
        return (
            "The local AI could not download its models. Is the internet connection working? It tries again by itself."
        )
    if state["model"]:
        percent = f" ({state['percent']}%)" if state["percent"] is not None else ""
        return f"Downloading the AI model {state['model']}{percent}. This happens once, on the first start."
    return LOCAL_DOWNLOADING


def _check_ollama(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    message = str(_error_body(resp).get("message", ""))[:300]
    if resp.status_code == 404 and "not found" in message.lower():
        raise ProviderError(downloading_message())
    if "memory" in message.lower():
        raise ProviderError(
            f"The local AI needs more memory. In Docker Desktop open Settings, Resources and give it at least 5 GB. "
            f"({message})"
        )
    raise ProviderError(f"The local AI service returned an error ({resp.status_code}): {message}")


def _ollama_unreachable(exc: Exception) -> ProviderError:
    log.warning("Ollama unreachable: %s", exc)
    return ProviderError(LOCAL_STARTING)


def _embed_ollama(cfg: ProviderConfig, texts: list[str]) -> list[list[float]]:
    try:
        with _client(300) as client:
            resp = client.post(f"{cfg.ollama_base_url}/api/embed", json={"model": cfg.embed_model, "input": texts})
    except httpx.HTTPError as exc:
        raise _ollama_unreachable(exc) from exc
    _check_ollama(resp)
    return resp.json()["embeddings"]


async def _stream_ollama(cfg: ProviderConfig, system: str, user: str) -> AsyncIterator[str]:
    payload = {
        "model": cfg.ollama_chat_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": 0, "num_ctx": LOCAL_CONTEXT, "num_predict": LOCAL_MAX_ANSWER},
    }
    try:
        async with _stream(f"{cfg.ollama_base_url}/api/chat", payload, 600) as resp:
            _check_ollama(resp)
            async for line in resp.aiter_lines():
                event = json.loads(line) if line else {}
                if event.get("error"):
                    raise ProviderError(f"The local AI stopped with an error: {str(event['error'])[:300]}")
                yield event.get("message", {}).get("content", "")
    except httpx.HTTPError as exc:
        raise _ollama_unreachable(exc) from exc


def _load_ollama(cfg: ProviderConfig) -> None:
    payload = {"model": cfg.ollama_chat_model, "options": {"num_ctx": LOCAL_CONTEXT}}
    try:
        with _client(120) as client:
            client.post(f"{cfg.ollama_base_url}/api/generate", json=payload)
    except httpx.HTTPError as exc:  # it was only a head start: a real problem shows up with the question
        log.info("The local model was not loaded ahead: %s", exc)


def _list_ollama_models(cfg: ProviderConfig, timeout: float = 15.0) -> list[str]:
    try:
        with _client(timeout) as client:
            resp = client.get(f"{cfg.ollama_base_url}/api/tags")
    except httpx.HTTPError as exc:
        raise _ollama_unreachable(exc) from exc
    if resp.status_code >= 400:
        raise ProviderError(f"The local AI service returned an error ({resp.status_code}).")
    return [m["name"] for m in resp.json().get("models", [])]


def _has_model(installed: list[str], model: str) -> bool:
    return model in installed or f"{model}:latest" in installed


def local_status(cfg: ProviderConfig, embedding_only: bool = False) -> tuple[bool, str]:
    """Is the managed local AI up with its models downloaded?"""
    try:
        installed = _list_ollama_models(cfg, timeout=3.0)
    except ProviderError:
        return False, LOCAL_STARTING
    needed = [cfg.ollama_embed_model] if embedding_only else [cfg.ollama_embed_model, cfg.ollama_chat_model]
    if not all(_has_model(installed, model) for model in needed):
        return False, downloading_message()
    return True, "Local AI is ready."


# --------------------------------------------------------------------------- OpenAI-compatible API


def _openai_headers(cfg: ProviderConfig) -> dict[str, str]:
    if not cfg.openai_api_key:
        raise ProviderError(f"No {config.CLOUD_NAME} API key is set. Add one in Settings.")
    return {"Authorization": f"Bearer {cfg.openai_api_key}"}


def _openai_unreachable(exc: Exception) -> ProviderError:
    return ProviderError(f"Cannot reach {config.CLOUD_NAME} ({type(exc).__name__}). Check the internet connection.")


def _check_openai(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    message = str(_error_body(resp).get("message", ""))[:300]
    if resp.status_code in (401, 403) or "api key not valid" in message.lower():
        raise ProviderError(f"{config.CLOUD_NAME} rejected the API key. {message}")
    if resp.status_code == 429:
        raise ProviderError(
            f"{config.CLOUD_NAME} is refusing requests: the rate limit or the quota is used up. "
            f"Try again in a minute. {message}"
        )
    raise ProviderError(f"{config.CLOUD_NAME} error {resp.status_code}: {message}")


def _fit_dimensions(model: str, vec: list[float]) -> list[float]:
    """Gemini embedding models are Matryoshka-trained: their 3072-dimension vectors can be cut
    to the first EMBED_DIM values and re-normalized. Gemini's OpenAI-compatible endpoint does not
    document a `dimensions` parameter, so the cut happens here. Other vectors pass through unchanged."""
    if len(vec) <= EMBED_DIM or not model.startswith("gemini-embedding"):
        return vec
    cut = vec[:EMBED_DIM]
    norm = math.sqrt(sum(x * x for x in cut)) or 1.0
    return [x / norm for x in cut]


def _embed_openai(
    cfg: ProviderConfig, texts: list[str], waits: tuple[float, ...], sleep: Callable[[float], object], quick: bool
) -> list[list[float]]:
    headers = _openai_headers(cfg)
    payload: dict = {"model": cfg.openai_embed_model, "input": texts}
    if cfg.openai_embed_model.startswith("text-embedding-3"):
        payload["dimensions"] = EMBED_DIM
    try:
        with _client(120) as client:
            for wait in (*waits, None):
                resp = client.post(f"{config.OPENAI_BASE_URL}/embeddings", json=payload, headers=headers)
                pause = _pause(resp, wait, quick)
                if pause is None:
                    break
                sleep(pause)
    except httpx.HTTPError as exc:
        raise _openai_unreachable(exc) from exc
    _check_openai(resp)
    data = resp.json()["data"]
    if all("index" in item for item in data):  # optional in some compatible APIs
        data.sort(key=lambda item: item["index"])
    return [_fit_dimensions(cfg.openai_embed_model, item["embedding"]) for item in data]


async def _stream_openai(cfg: ProviderConfig, system: str, user: str) -> AsyncIterator[str]:
    payload = {
        "model": cfg.openai_chat_model,
        "stream": True,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    headers = _openai_headers(cfg)
    try:
        async with _stream(f"{config.OPENAI_BASE_URL}/chat/completions", payload, 120, headers, QUICK_RETRY) as resp:
            _check_openai(resp)
            async for line in resp.aiter_lines():
                data = line.removeprefix("data:").strip() if line.startswith("data:") else ""
                if not data or data == "[DONE]":
                    continue
                event = json.loads(data)
                if event.get("error"):
                    raise ProviderError(f"{config.CLOUD_NAME} stopped with an error: {str(event['error'])[:300]}")
                for choice in event.get("choices", [])[:1]:
                    yield (choice.get("delta") or {}).get("content") or ""
    except httpx.HTTPError as exc:
        raise _openai_unreachable(exc) from exc


# --------------------------------------------------------------------------- public API


def provider_status(cfg: ProviderConfig, embedding_only: bool = False) -> tuple[bool, str]:
    """Is the ACTIVE provider usable right now? (local: service up + models downloaded; openai: key set)
    embedding_only: indexing a file needs just the small search model, which is downloaded first."""
    if cfg.provider == "openai":
        if cfg.openai_api_key:
            return True, f"{config.CLOUD_NAME} is configured."
        return False, f"{config.CLOUD_NAME} is selected but no API key is set. Add one in Settings."
    return local_status(cfg, embedding_only)


def embed_texts(
    cfg: ProviderConfig,
    texts: list[str],
    kind: str = "document",
    retry_waits: tuple[float, ...] = QUICK_RETRY,
    sleep: Callable[[float], object] = time.sleep,
) -> list[list[float]]:
    """Vectors for up to EMBED_BATCH texts. kind is 'document' or 'query': some models tell them apart,
    and behind a query there is a person who waits."""
    if not texts:
        return []
    for_passage, for_question = EMBED_LABELS.get(cfg.embed_model.split(":")[0], ("", ""))
    label = for_passage if kind == "document" else for_question
    texts = [label + text for text in texts]
    local = cfg.provider == "local"
    vectors = (
        _embed_ollama(cfg, texts) if local else _embed_openai(cfg, texts, retry_waits, sleep, quick=kind == "query")
    )
    if len(vectors) != len(texts):
        raise ProviderError("The embedding provider returned an unexpected number of vectors.")
    for vec in vectors:
        if len(vec) != EMBED_DIM:
            raise ProviderError(
                f"Embedding model '{cfg.embed_model}' returns {len(vec)}-dimension vectors, "
                f"but this app stores {EMBED_DIM}. Use a text-embedding-3-* or gemini-embedding-* model."
            )
    return vectors


def stream_chat(cfg: ProviderConfig, system: str, user: str) -> AsyncIterator[str]:
    """The model's reply, piece by piece as it is written."""
    return _stream_ollama(cfg, system, user) if cfg.provider == "local" else _stream_openai(cfg, system, user)


def warm_up(cfg: ProviderConfig) -> None:
    """Load the local model into memory, which takes up to half a minute. Not needed for a cloud AI."""
    if cfg.provider == "local":
        _load_ollama(cfg)


def test_connection(cfg: ProviderConfig) -> dict:
    """Real calls against the active provider. Returns {ok, message, checks:[{name, ok, detail}]}."""
    checks: list[dict] = []

    def run(name: str, check: Callable[[], str]) -> bool:
        try:
            checks.append({"name": name, "ok": True, "detail": check()})
            return True
        except ProviderError as exc:
            checks.append({"name": name, "ok": False, "detail": str(exc)})
        except Exception as exc:  # unexpected response shape etc.
            log.exception("connection test step failed: %s", name)
            checks.append({"name": name, "ok": False, "detail": f"Unexpected error: {exc}"})
        return False

    def service() -> str:
        _list_ollama_models(cfg, timeout=5.0)
        return "Local AI service is running"

    def models() -> str:
        ready, message = local_status(cfg)
        if not ready:
            raise ProviderError(message)
        return "Chat and embedding models are installed"

    def key() -> str:
        _openai_headers(cfg)
        return "API key is set"

    def embedding() -> str:
        vectors = embed_texts(cfg, ["connection test"], "query")
        return f"{cfg.embed_model} works ({len(vectors[0])} dimensions)"

    async def reply() -> str:
        return "".join([piece async for piece in stream_chat(cfg, "Reply with the single word OK.", "ping")])

    def chat() -> str:
        if not asyncio.run(reply()).strip():
            raise ProviderError(f"{cfg.chat_model} sent an empty answer.")
        return f"{cfg.chat_model} answered"

    basics = [("Local AI service", service), ("Models", models)] if cfg.provider == "local" else [("API key", key)]
    if all(run(name, check) for name, check in basics):
        run("Embedding model", embedding)
        run("Chat model", chat)

    ok = all(check["ok"] for check in checks)
    return {
        "ok": ok,
        "message": "Connection successful." if ok else "Connection failed. See details below.",
        "checks": checks,
    }
