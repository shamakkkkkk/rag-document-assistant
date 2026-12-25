"""LLM + embedding providers: local Ollama (managed by docker compose) and OpenAI. Plain HTTP via httpx."""
import logging
import math

import httpx

from app import config
from app.config import EMBED_DIM
from app.services import pull_state
from app.services.settings_store import ProviderConfig

log = logging.getLogger(__name__)

LOCAL_STARTING = "The local AI service is starting up. Wait a minute and try again."
LOCAL_DOWNLOADING = (
    "The local AI models are downloading automatically (first start only, this can take several "
    "minutes). Try again shortly."
)


def downloading_message() -> str:
    state = pull_state.snapshot()
    if state["error"]:
        return (
            "The local AI models could not be downloaded yet (is the internet connection working?). "
            "Retrying automatically."
        )
    if state["model"]:
        percent = f" ({state['percent']}%)" if state["percent"] is not None else ""
        return f"Downloading the local AI model {state['model']}{percent}. This happens once, on the first start."
    return LOCAL_DOWNLOADING


class ProviderError(Exception):
    """A provider problem with a message that is safe and useful to show to the user."""


def _client(read_timeout: float = 120.0) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(read_timeout, connect=10.0))


def _error_text(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error")
        if isinstance(err, dict):
            return str(err.get("message", ""))[:300]
        if err:
            return str(err)[:300]
    except Exception:
        pass
    return resp.text[:200]


# --------------------------------------------------------------------------- Ollama (local)


def _check_ollama(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    text = _error_text(resp)
    if resp.status_code == 404 and "not found" in text.lower():
        raise ProviderError(downloading_message())
    raise ProviderError(f"The local AI service returned an error ({resp.status_code}): {text}")


def _ollama_unreachable(exc: Exception) -> ProviderError:
    log.warning("Ollama unreachable: %s", exc)
    return ProviderError(LOCAL_STARTING)


def _embed_ollama(cfg: ProviderConfig, texts: list[str], kind: str) -> list[list[float]]:
    model = cfg.ollama_embed_model
    prefix = ""
    if "nomic" in model.lower():  # nomic-embed-text expects task prefixes
        prefix = "search_document: " if kind == "document" else "search_query: "
    out: list[list[float]] = []
    with _client(300) as client:
        for i in range(0, len(texts), 16):
            batch = [prefix + t for t in texts[i : i + 16]]
            try:
                resp = client.post(f"{cfg.ollama_base_url}/api/embed", json={"model": model, "input": batch})
            except httpx.HTTPError as exc:
                raise _ollama_unreachable(exc) from exc
            _check_ollama(resp)
            out.extend(resp.json()["embeddings"])
    return out


def _chat_ollama(cfg: ProviderConfig, system: str, user: str) -> str:
    payload = {
        "model": cfg.ollama_chat_model,
        "stream": False,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": 0, "num_ctx": 4096},
    }
    try:
        with _client(600) as client:
            resp = client.post(f"{cfg.ollama_base_url}/api/chat", json=payload)
    except httpx.HTTPError as exc:
        raise _ollama_unreachable(exc) from exc
    _check_ollama(resp)
    return resp.json()["message"]["content"]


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


def local_status(cfg: ProviderConfig) -> tuple[bool, str]:
    """Is the managed local AI up with both models downloaded?"""
    try:
        installed = _list_ollama_models(cfg, timeout=3.0)
    except ProviderError:
        return False, LOCAL_STARTING
    if not (_has_model(installed, cfg.ollama_chat_model) and _has_model(installed, cfg.ollama_embed_model)):
        return False, downloading_message()
    return True, "Local AI is ready."


# --------------------------------------------------------------------------- OpenAI


def _openai_headers(cfg: ProviderConfig) -> dict[str, str]:
    if not cfg.openai_api_key:
        raise ProviderError("No OpenAI API key is set. Add one in Settings.")
    return {"Authorization": f"Bearer {cfg.openai_api_key}"}


def _openai_unreachable(exc: Exception) -> ProviderError:
    return ProviderError(f"Cannot reach OpenAI ({type(exc).__name__}). Check the internet connection.")


def _check_openai(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    text = _error_text(resp)
    if resp.status_code == 401:
        raise ProviderError(f"OpenAI rejected the API key (401). {text}")
    if resp.status_code == 429:
        raise ProviderError(f"OpenAI rate limit or quota reached (429). {text}")
    raise ProviderError(f"OpenAI error {resp.status_code}: {text}")


def _fit_dimensions(model: str, vec: list[float]) -> list[float]:
    """Gemini embedding models are Matryoshka-trained: their 3072-dimension vectors can be cut
    to the first EMBED_DIM values and re-normalized. Gemini's OpenAI-compatible endpoint does not
    document a `dimensions` parameter, so the cut happens here. Other vectors pass through unchanged."""
    if len(vec) <= EMBED_DIM or not model.startswith("gemini-embedding"):
        return vec
    cut = vec[:EMBED_DIM]
    norm = math.sqrt(sum(x * x for x in cut)) or 1.0
    return [x / norm for x in cut]


def _embed_openai(cfg: ProviderConfig, texts: list[str]) -> list[list[float]]:
    headers = _openai_headers(cfg)
    out: list[list[float]] = []
    with _client(120) as client:
        for i in range(0, len(texts), 64):
            payload: dict = {"model": cfg.openai_embed_model, "input": texts[i : i + 64]}
            if cfg.openai_embed_model.startswith("text-embedding-3"):
                payload["dimensions"] = EMBED_DIM
            try:
                resp = client.post(f"{config.OPENAI_BASE_URL}/embeddings", json=payload, headers=headers)
            except httpx.HTTPError as exc:
                raise _openai_unreachable(exc) from exc
            _check_openai(resp)
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            out.extend(_fit_dimensions(cfg.openai_embed_model, d["embedding"]) for d in data)
    return out


def _chat_openai(cfg: ProviderConfig, system: str, user: str) -> str:
    payload = {
        "model": cfg.openai_chat_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    headers = _openai_headers(cfg)
    try:
        with _client(120) as client:
            resp = client.post(f"{config.OPENAI_BASE_URL}/chat/completions", json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise _openai_unreachable(exc) from exc
    _check_openai(resp)
    return resp.json()["choices"][0]["message"]["content"] or ""


# --------------------------------------------------------------------------- public API


def provider_status(cfg: ProviderConfig) -> tuple[bool, str]:
    """Is the ACTIVE provider usable right now? (local: service up + models downloaded; openai: key set)"""
    if cfg.provider == "openai":
        if cfg.openai_api_key:
            return True, "OpenAI is configured."
        return False, "OpenAI is selected but no API key is set. Add one in Settings."
    return local_status(cfg)


def embed_texts(cfg: ProviderConfig, texts: list[str], kind: str = "document") -> list[list[float]]:
    """kind is 'document' or 'query' (only some models use it)."""
    if not texts:
        return []
    vectors = _embed_ollama(cfg, texts, kind) if cfg.provider == "local" else _embed_openai(cfg, texts)
    if len(vectors) != len(texts):
        raise ProviderError("The embedding provider returned an unexpected number of vectors.")
    for vec in vectors:
        if len(vec) != EMBED_DIM:
            raise ProviderError(
                f"Embedding model '{cfg.embed_model}' returns {len(vec)}-dimension vectors, "
                f"but this app stores {EMBED_DIM}. Use a text-embedding-3-* or gemini-embedding-* model."
            )
    return vectors


def chat_completion(cfg: ProviderConfig, system: str, user: str) -> str:
    return _chat_ollama(cfg, system, user) if cfg.provider == "local" else _chat_openai(cfg, system, user)


def test_connection(cfg: ProviderConfig) -> dict:
    """Real calls against the active provider. Returns {ok, message, checks:[{name, ok, detail}]}."""
    checks: list[dict] = []

    def run(name: str, fn) -> bool:
        try:
            checks.append({"name": name, "ok": True, "detail": fn() or "OK"})
            return True
        except ProviderError as exc:
            checks.append({"name": name, "ok": False, "detail": str(exc)})
        except Exception as exc:  # unexpected response shape etc.
            log.exception("connection test step failed: %s", name)
            checks.append({"name": name, "ok": False, "detail": f"Unexpected error: {exc}"})
        return False

    def embed_check() -> str:
        vectors = embed_texts(cfg, ["connection test"], "query")
        return f"Embedding model works ({len(vectors[0])} dimensions)"

    if cfg.provider == "local":

        def service() -> str:
            _list_ollama_models(cfg, timeout=5.0)
            return "Local AI service is running"

        def models() -> str:
            ready, message = local_status(cfg)
            if not ready:
                raise ProviderError(message)
            return "Chat and embedding models are installed"

        if run("Local AI service", service) and run("Models", models):
            run("Test embedding", embed_check)
    else:

        def key() -> str:
            _openai_headers(cfg)
            return "API key is set"

        def chat() -> str:
            _chat_openai(cfg, "Reply with the single word OK.", "ping")
            return f"Chat model '{cfg.openai_chat_model}' answered"

        if run("API key", key):
            run("Embedding model", embed_check)
            run("Chat model", chat)

    ok = bool(checks) and all(c["ok"] for c in checks)
    return {
        "ok": ok,
        "message": "Connection successful." if ok else "Connection failed. See details below.",
        "checks": checks,
    }
