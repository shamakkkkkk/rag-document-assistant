from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Chunk, Document
from app.schemas import StatsOut
from app.services import providers
from app.services.rag import count_searchable
from app.services.settings_store import get_config

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)):
    cfg = get_config(db)
    provider_ready, provider_message = providers.provider_status(cfg)
    counts = dict(db.execute(select(Document.status, func.count(Document.id)).group_by(Document.status)).all())
    return StatsOut(
        documents_total=sum(counts.values()),
        documents_ready=counts.get("ready", 0),
        documents_processing=counts.get("processing", 0),
        documents_failed=counts.get("failed", 0),
        chunks_total=db.scalar(select(func.count(Chunk.id))) or 0,
        provider=cfg.provider,
        chat_model=cfg.chat_model,
        embed_model=cfg.embed_model,
        provider_ready=provider_ready,
        provider_message=provider_message,
        searchable_documents=count_searchable(db, cfg),
    )
