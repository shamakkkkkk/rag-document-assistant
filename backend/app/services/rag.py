"""The answer pipeline: find passages in PostgreSQL, then let the model answer from them."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services import providers
from app.services.rag_core import Hit, generate_answer, not_found, standalone_question
from app.services.settings_store import ProviderConfig, get_config


def _searchable(workspace: str, cfg: ProviderConfig, document_ids: list[int] | None = None) -> list:
    """Conditions for documents that can be searched now. Vectors of different models can't be
    compared, so a document counts only if the active model has indexed it."""
    conditions = [
        Document.workspace == workspace,
        Document.status == "ready",
        Document.provider == cfg.provider,
        Document.embed_model == cfg.embed_model,
    ]
    if document_ids:
        conditions.append(Document.id.in_(document_ids))
    return conditions


def count_searchable(db: Session, workspace: str, cfg: ProviderConfig, document_ids: list[int] | None = None) -> int:
    return db.scalar(select(func.count(Document.id)).where(*_searchable(workspace, cfg, document_ids))) or 0


def retrieve(
    db: Session,
    workspace: str,
    cfg: ProviderConfig,
    query_vectors: list[list[float]],
    k: int,
    document_ids: list[int] | None = None,
) -> list[Hit]:
    """The k passages closest to any of the queries, best first."""
    found: dict[int, Hit] = {}
    for vector in query_vectors:
        distance = Chunk.embedding.cosine_distance(vector).label("distance")
        statement = (
            select(Chunk.id, Chunk.document_id, Document.filename, Chunk.page, Chunk.content, distance)
            .join(Document, Document.id == Chunk.document_id)
            .where(*_searchable(workspace, cfg, document_ids))
            .order_by(distance)
            .limit(k)
        )
        for row in db.execute(statement):
            similarity = 1.0 - float(row.distance)
            if row.id not in found or found[row.id].similarity < similarity:
                found[row.id] = Hit(row.id, row.document_id, row.filename, row.page, row.content, similarity)
    return sorted(found.values(), key=lambda hit: hit.similarity, reverse=True)[:k]


def _nothing_to_search(db: Session, workspace: str, cfg: ProviderConfig, document_ids: list[int] | None) -> str:
    query = select(Document.status, func.count()).where(Document.workspace == workspace).group_by(Document.status)
    if document_ids:
        query = query.where(Document.id.in_(document_ids))
    counts = dict(db.execute(query).all())
    if counts.get("processing"):
        return "Your documents are still being read. Try again in a moment."
    if counts.get("ready"):
        return "Your documents were read by a different AI model. They have to be read again first."
    return "Add a document first, then ask questions about it."


def _prepare(workspace: str, document_ids: list[int] | None) -> tuple[ProviderConfig, int, str]:
    """The AI to use, how many documents it can search, and an explanation if there are none."""
    with SessionLocal() as db:
        cfg = get_config(db)
        searchable = count_searchable(db, workspace, cfg, document_ids)
        problem = "" if searchable else _nothing_to_search(db, workspace, cfg, document_ids)
    if searchable:
        ready, message = providers.provider_status(cfg)
        if not ready:
            raise providers.ProviderError(message)
    return cfg, searchable, problem


def _search(workspace: str, cfg: ProviderConfig, queries: list[str], document_ids: list[int] | None) -> list[Hit]:
    """The passages that are similar enough to one of the queries, best first."""
    vectors = providers.embed_texts(cfg, queries, "query")
    with SessionLocal() as db:
        hits = retrieve(db, workspace, cfg, vectors, config.TOP_K, document_ids)
    return [hit for hit in hits if hit.similarity >= cfg.min_similarity]


async def answer_events(
    workspace: str,
    question: str,
    history: list[tuple[str, str]] | None = None,
    document_ids: list[int] | None = None,
) -> AsyncIterator[dict]:
    """Answer a question step by step. Yields "status" events while working, then the events of
    generate_answer(). The last event is always "done" or an exception (ProviderError).

    The model can take minutes. While it works, neither a thread nor a database connection is held,
    so slow answers can't block other users. When the reader leaves, the request is cancelled and
    the model stops as well."""
    cfg, searchable, problem = await asyncio.to_thread(_prepare, workspace, document_ids)
    if problem:
        yield {"type": "done", "status": "no_documents", "answer": problem, "sources": []}
        return

    def stream(system: str, user: str) -> AsyncIterator[str]:
        return providers.stream_chat(cfg, system, user)

    yield {"type": "status", "stage": "searching", "documents": searchable}
    query = await standalone_question(question, history or [], stream)
    # Search with both versions of a follow-up: a poor rewrite then can't lose good passages.
    hits = await asyncio.to_thread(_search, workspace, cfg, list(dict.fromkeys([query, question])), document_ids)
    if not hits:  # first gate: nothing similar enough, the model isn't even asked
        yield not_found()
        return

    yield {"type": "status", "stage": "reading", "passages": len(hits), "query": query}
    async with aclosing(generate_answer(query, hits, stream)) as events:
        async for event in events:
            yield event
