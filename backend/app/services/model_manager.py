"""Downloads the local AI models automatically (no manual `ollama pull`).

A background thread starts with the API, waits for the Ollama service, then pulls any missing
model through Ollama's HTTP API, retrying until it succeeds. Progress is exposed via pull_state.
It re-checks every 30 seconds, so a wiped volume heals itself too.
"""

import json
import logging
import threading

import httpx

from app import config
from app.services import pull_state
from app.services.providers import ProviderError, _has_model, _list_ollama_models
from app.services.settings_store import ProviderConfig

log = logging.getLogger(__name__)


def _local_config() -> ProviderConfig:
    return ProviderConfig(
        provider="local",
        ollama_base_url=config.OLLAMA_BASE_URL,
        ollama_chat_model=config.OLLAMA_CHAT_MODEL,
        ollama_embed_model=config.OLLAMA_EMBED_MODEL,
        openai_api_key="",
        openai_chat_model="",
        openai_embed_model="",
    )


def _pull(base_url: str, model: str) -> None:
    """Pull one model, streaming progress. Raises on failure."""
    log.info("Downloading local model %s ...", model)
    pull_state.update(model=model, percent=0, error=None)
    # Ollama reports progress all the time. Silence for minutes means a dead connection: give up,
    # and the loop in _run() starts again where the download stopped.
    timeout = httpx.Timeout(300.0, connect=10.0)
    with (
        httpx.Client(timeout=timeout) as client,
        client.stream("POST", f"{base_url}/api/pull", json={"model": model, "stream": True}) as resp,
    ):
        if resp.status_code >= 400:
            resp.read()
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        for line in resp.iter_lines():
            if not line:
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if data.get("error"):
                raise RuntimeError(str(data["error"])[:200])
            total = data.get("total") or 0
            if total > 5_000_000:  # ignore tiny metadata layers so the percentage doesn't jump
                percent = int((data.get("completed") or 0) * 100 / total)
                pull_state.update(percent=max(0, min(100, percent)))
            if data.get("status") == "success":
                break
    log.info("Local model %s is ready.", model)


def _run(stop: threading.Event) -> None:
    cfg = _local_config()
    # Embedding model first (small): uploads work as soon as it is installed.
    needed = [config.OLLAMA_EMBED_MODEL, config.OLLAMA_CHAT_MODEL]
    while not stop.is_set():
        try:
            installed = _list_ollama_models(cfg, timeout=5.0)
        except ProviderError:
            stop.wait(3)  # Ollama is still starting
            continue
        except Exception:
            log.exception("Could not list local models")
            stop.wait(10)
            continue

        missing = [m for m in needed if not _has_model(installed, m)]
        if not missing:
            pull_state.update(model=None, percent=None, error=None)
            stop.wait(30)
            continue

        try:
            for model in missing:
                if stop.is_set():
                    return
                _pull(cfg.ollama_base_url, model)
            pull_state.update(model=None, percent=None, error=None)
        except Exception as exc:
            log.warning("Model download failed: %s (retrying in 10s)", exc)
            pull_state.update(model=None, percent=None, error=str(exc)[:200])
            stop.wait(10)


def start() -> threading.Event | None:
    """Start the background downloader. Returns an Event that stops it (or None if disabled)."""
    if not (config.AUTO_PULL_MODELS and config.LOCAL_AI_ENABLED):
        return None
    stop = threading.Event()
    threading.Thread(target=_run, args=(stop,), name="model-manager", daemon=True).start()
    return stop
