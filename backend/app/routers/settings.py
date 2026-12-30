from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import config
from app.db import get_db
from app.dependencies import rate_limit, require_unlocked_settings
from app.schemas import SettingsOut, SettingsUpdate, TestResult
from app.services import providers
from app.services.settings_store import (
    PLAIN_KEYS,
    PROVIDERS,
    get_config,
    mask_key,
    save_settings,
    stored_api_key_source,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _to_out(db: Session) -> SettingsOut:
    cfg = get_config(db)
    return SettingsOut(
        provider=cfg.provider,
        local_ai_enabled=config.LOCAL_AI_ENABLED,
        local_chat_model=cfg.ollama_chat_model,
        local_embed_model=cfg.ollama_embed_model,
        cloud_name=config.CLOUD_NAME,
        openai_chat_model=cfg.openai_chat_model,
        openai_embed_model=cfg.openai_embed_model,
        openai_api_key_set=bool(cfg.openai_api_key),
        # The full key is never returned, and strangers have no use for its last characters either.
        openai_api_key_masked="" if config.DEMO_MODE else mask_key(cfg.openai_api_key),
        openai_api_key_source=stored_api_key_source(db),
        read_only=config.DEMO_MODE,
    )


@router.get("", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return _to_out(db)


@router.put("", response_model=SettingsOut, dependencies=[Depends(require_unlocked_settings)])
def update_settings(update: SettingsUpdate, db: Session = Depends(get_db)):
    values: dict[str, str] = {}
    for key in PLAIN_KEYS:
        value = getattr(update, key)
        if value is None:
            continue
        value = value.strip()
        if not value:
            raise HTTPException(400, f"{key} cannot be empty.")
        if key == "provider" and value not in PROVIDERS:
            raise HTTPException(400, "provider must be 'local' or 'openai'.")
        if key == "provider" and value == "local" and not config.LOCAL_AI_ENABLED:
            raise HTTPException(400, f"Local AI is not available on this server. Use {config.CLOUD_NAME}.")
        values[key] = value

    api_key = (update.openai_api_key or "").strip() or None
    save_settings(db, values, api_key, update.clear_openai_api_key)
    return _to_out(db)


@router.post("/test", response_model=TestResult, dependencies=[Depends(rate_limit("question"))])
def test_settings(db: Session = Depends(get_db)):
    """Tests the currently saved provider with real requests."""
    return providers.test_connection(get_config(db))
