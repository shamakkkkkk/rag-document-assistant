from app.services import providers, pull_state
from app.services.settings_store import ProviderConfig


def make_cfg(provider="local", key=""):
    return ProviderConfig(
        provider=provider,
        ollama_base_url="http://ollama:11434",
        ollama_chat_model="llama3.2",
        ollama_embed_model="nomic-embed-text",
        openai_api_key=key,
        openai_chat_model="gpt-4o-mini",
        openai_embed_model="text-embedding-3-small",
    )


def test_has_model_matches_latest_tag():
    assert providers._has_model(["llama3.2:latest"], "llama3.2")
    assert providers._has_model(["llama3.2:3b"], "llama3.2:3b")
    assert not providers._has_model(["other:latest"], "llama3.2")


def test_local_status_downloading(monkeypatch):
    pull_state.reset()
    monkeypatch.setattr(providers, "_list_ollama_models", lambda cfg, timeout=15.0: ["nomic-embed-text:latest"])
    ready, message = providers.local_status(make_cfg())
    assert not ready and message == providers.LOCAL_DOWNLOADING


def test_local_status_ready(monkeypatch):
    monkeypatch.setattr(
        providers, "_list_ollama_models", lambda cfg, timeout=15.0: ["llama3.2:latest", "nomic-embed-text:latest"]
    )
    assert providers.local_status(make_cfg()) == (True, "Local AI is ready.")


def test_local_status_service_down(monkeypatch):
    def down(cfg, timeout=15.0):
        raise providers.ProviderError("x")

    monkeypatch.setattr(providers, "_list_ollama_models", down)
    ready, message = providers.local_status(make_cfg())
    assert not ready and message == providers.LOCAL_STARTING


def test_download_progress_is_shown(monkeypatch):
    monkeypatch.setattr(providers, "_list_ollama_models", lambda cfg, timeout=15.0: [])
    pull_state.update(model="llama3.2", percent=42, error=None)
    try:
        ready, message = providers.local_status(make_cfg())
        assert not ready and "llama3.2" in message and "42%" in message
        pull_state.update(error="network down")
        assert "Retrying automatically" in providers.local_status(make_cfg())[1]
    finally:
        pull_state.reset()


def test_openai_status_needs_key():
    assert providers.provider_status(make_cfg("openai", ""))[0] is False
    assert providers.provider_status(make_cfg("openai", "sk-x"))[0] is True


def test_wrong_embedding_dimension_is_rejected(monkeypatch):
    monkeypatch.setattr(providers, "_embed_ollama", lambda cfg, texts, kind: [[0.1] * 10 for _ in texts])
    try:
        providers.embed_texts(make_cfg(), ["a"])
    except providers.ProviderError as exc:
        assert "768" in str(exc)
    else:
        raise AssertionError("expected ProviderError")


def test_fit_dimensions_cuts_and_normalizes_gemini_vectors():
    vec = [1.0] * 3072
    out = providers._fit_dimensions("gemini-embedding-001", vec)
    assert len(out) == 768
    assert abs(sum(x * x for x in out) - 1.0) < 1e-9


def test_fit_dimensions_leaves_other_models_alone():
    vec = [1.0] * 1536
    assert providers._fit_dimensions("text-embedding-ada-002", vec) is vec
    short = [0.5] * 768
    assert providers._fit_dimensions("gemini-embedding-001", short) is short
