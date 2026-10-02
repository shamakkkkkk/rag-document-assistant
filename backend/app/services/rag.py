from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.models import Chunk, Document
from app.services import providers
from app.services.rag_core import Hit, answer_from_hits
from app.services.settings_store import ProviderConfig, get_config


def count_searchable(db: Session, cfg: ProviderConfig) -> int:
    return db.scalar(
        select(func.count(Document.id)).where(
            Document.status == "ready",
            Document.provider == cfg.provider,
            Document.embed_model == cfg.embed_model,
        )
    ) or 0


def retrieve(db: Session, cfg: ProviderConfig, query_vector: list[float], k: int) -> list[Hit]:
    distance = Chunk.embedding.cosine_distance(query_vector)
    stmt = (
        select(Chunk.id, Chunk.document_id, Document.filename, Chunk.page, Chunk.content, distance.label("distance"))
        .join(Document, Document.id == Chunk.document_id)
        .where(
            Document.status == "ready",
            Document.provider == cfg.provider,
            Document.embed_model == cfg.embed_model,
        )
        .order_by(distance)
        .limit(k)
    )
    return [
        Hit(
            chunk_id=r.id,
            document_id=r.document_id,
            filename=r.filename,
            page=r.page,
            content=r.content,
            similarity=1.0 - float(r.distance),
        )
        for r in db.execute(stmt)
    ]


def answer_question(db: Session, question: str) -> dict:
    cfg = get_config(db)
    ok, message = providers.provider_status(cfg)
    if not ok:
        raise providers.ProviderError(message)

    if count_searchable(db, cfg) == 0:
        total_ready = db.scalar(select(func.count(Document.id)).where(Document.status == "ready")) or 0
        if total_ready:
            msg = (
                "None of your documents were indexed with the current provider/embedding model "
                f"({cfg.provider} / {cfg.embed_model}). Switch back in Settings or re-upload them."
            )
        else:
            msg = "Upload a document first, then ask questions about it."
        return {"status": "no_documents", "answer": msg, "sources": []}

    query_vector = providers.embed_texts(cfg, [question], "query")[0]
    hits = retrieve(db, cfg, query_vector, config.TOP_K)
    return answer_from_hits(
        question, hits, cfg.min_similarity, lambda system, user: providers.chat_completion(cfg, system, user)
    )
