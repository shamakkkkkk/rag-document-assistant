from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.models import Setting

PLAIN_KEYS = ["provider", "openai_chat_model", "openai_embed_model"]
API_KEY = "openai_api_key"
PROVIDERS = ("local", "openai")


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    ollama_base_url: str
    ollama_chat_model: str
    ollama_embed_model: str
    openai_api_key: str
    openai_chat_model: str
    openai_embed_model: str

    @property
    def embed_model(self) -> str:
        return self.ollama_embed_model if self.provider == "local" else self.openai_embed_model

    @property
    def chat_model(self) -> str:
        return self.ollama_chat_model if self.provider == "local" else self.openai_chat_model

    @property
    def min_similarity(self) -> float:
        return config.MIN_SIMILARITY_LOCAL if self.provider == "local" else config.MIN_SIMILARITY_OPENAI



def _load(db: Session) -> dict[str, str]:
    return {row.key: row.value for row in db.execute(select(Setting)).scalars()}


def get_config(db: Session) -> ProviderConfig:
    stored = _load(db)

    def pick(key: str) -> str:
        return stored.get(key) or config.DEFAULT_SETTINGS[key]

    provider = pick("provider")
    if provider not in PROVIDERS:
        provider = "local"
    if provider == "local" and not config.LOCAL_AI_ENABLED:
        provider = "openai"
    return ProviderConfig(
        provider=provider,
        ollama_base_url=config.OLLAMA_BASE_URL,
        ollama_chat_model=config.OLLAMA_CHAT_MODEL,
        ollama_embed_model=config.OLLAMA_EMBED_MODEL,
        openai_api_key=stored.get(API_KEY) or config.ENV_OPENAI_API_KEY,
        openai_chat_model=pick("openai_chat_model"),
        openai_embed_model=pick("openai_embed_model"),
    )


def stored_api_key_source(db: Session) -> str:
    """'ui' if a key was saved from the UI, 'env' if it comes from the environment, '' if none."""
    if _load(db).get(API_KEY):
        return "ui"
    return "env" if config.ENV_OPENAI_API_KEY else ""


def _upsert(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def save_settings(db: Session, values: dict[str, str], api_key: str | None, clear_api_key: bool) -> None:
    for key in PLAIN_KEYS:
        if key in values:
            _upsert(db, key, values[key])
    if clear_api_key:
        row = db.get(Setting, API_KEY)
        if row:
            db.delete(row)
    elif api_key:
        _upsert(db, API_KEY, api_key)
    db.commit()


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "••••"
    return f"{key[:3]}…{key[-4:]}"
