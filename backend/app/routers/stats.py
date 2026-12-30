from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.db import get_db
from app.dependencies import get_workspace
from app.models import Document
from app.schemas import StatsOut
from app.services import providers
from app.services.rag import count_searchable
from app.services.settings_store import get_config

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db), workspace: str = Depends(get_workspace)):
    """What the app shows in its frame: library size, AI provider and limits."""
    cfg = get_config(db)
    rows = db.execute(
        select(Document.status, func.count(), func.sum(Document.chunk_count))
        .where(Document.workspace == workspace)
        .group_by(Document.status)
    ).all()
    counts = {state: number for state, number, _ in rows}
    searchable = count_searchable(db, workspace, cfg)
    db.close()  # give the connection back: the check below waits for the AI service
    provider_ready, provider_message = providers.provider_status(cfg)
    return StatsOut(
        documents_total=sum(counts.values()),
        documents_ready=counts.get("ready", 0),
        documents_processing=counts.get("processing", 0),
        documents_failed=counts.get("failed", 0),
        chunks_total=sum(chunks for _, _, chunks in rows),
        provider=cfg.provider,
        provider_name="Local AI" if cfg.provider == "local" else config.CLOUD_NAME,
        chat_model=cfg.chat_model,
        embed_model=cfg.embed_model,
        provider_ready=provider_ready,
        provider_message=provider_message,
        searchable_documents=searchable,
        max_upload_mb=config.MAX_UPLOAD_MB,
        demo=config.DEMO_MODE,
        demo_keep_days=config.DEMO_KEEP_DAYS,
        source_url=config.SOURCE_URL,
    )


@router.post("/warm-up", status_code=status.HTTP_204_NO_CONTENT)
def warm_up(db: Session = Depends(get_db)):
    """Called when the app is opened: the first question then doesn't have to wait until the local
    model is loaded."""
    cfg = get_config(db)
    db.close()  # as above
    providers.warm_up(cfg)
