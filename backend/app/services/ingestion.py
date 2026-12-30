"""Indexing: gives every stored passage its vector.

The database is the queue. An upload stores the text of all passages first; the job then fills in
the missing vectors batch by batch. That makes the job safe to repeat: after a restart, a provider
error or a switch to another model it simply continues with the passages that have no vector yet.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from sqlalchemy import func, select, update
from sqlalchemy.orm.exc import StaleDataError

from app.db import SessionLocal
from app.models import Chunk, Document
from app.services import providers
from app.services.settings_store import ProviderConfig, get_config

log = logging.getLogger(__name__)

# Two documents at a time: more would only make the model and the database wait for each other.
WORKERS = 2
# Free AI plans allow few requests per minute, so a job waits for its turn instead of failing.
RETRY_WAITS = (5, 15, 30, 60, 60)
READY_CHECK = 2  # seconds between two looks at a local AI that isn't ready yet

INTERRUPTED = "Processing was interrupted by a server restart. Delete the file and upload it again."


class IngestionQueue:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._executor: ThreadPoolExecutor | None = None

    def start(self) -> None:
        self._stop.clear()
        self._executor = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="indexing")
        self._resume()

    def stop(self) -> None:
        self._stop.set()
        if self._executor:
            self._executor.shutdown(wait=True, cancel_futures=True)

    def submit(self, document_id: int) -> None:
        self._executor.submit(index_document, document_id, self._stop)

    def _resume(self) -> None:
        """Continue the documents that a restart interrupted."""
        with SessionLocal() as db:
            for doc in db.scalars(select(Document).where(Document.status == "processing").order_by(Document.id)):
                if doc.chunk_count:
                    self.submit(doc.id)
                else:  # left behind by version 1, which didn't save the text before indexing
                    doc.status, doc.error = "failed", INTERRUPTED
            db.commit()


queue = IngestionQueue()


def index_document(document_id: int, stop: threading.Event) -> None:
    """Background job. Leaves the document ready or failed, or untouched when the server stops."""
    try:
        while not stop.is_set():
            # No database connection is held while the model works: that can take minutes.
            batch = _next_batch(document_id)
            if batch is None:
                return
            cfg, passages = batch
            if not _ai_is_ready(cfg, stop):
                return
            vectors = providers.embed_texts(
                cfg, [text for _, text in passages], "document", retry_waits=RETRY_WAITS, sleep=stop.wait
            )
            with SessionLocal() as db:
                db.execute(
                    update(Chunk),
                    [
                        {"id": chunk_id, "embedding": vector}
                        for (chunk_id, _), vector in zip(passages, vectors, strict=True)
                    ],
                )
                db.commit()
    except providers.ProviderError as exc:
        _fail(document_id, str(exc))
    except StaleDataError:
        log.info("document %s was deleted while it was being read", document_id)
    except Exception:
        log.exception("indexing failed for document %s", document_id)
        _fail(document_id, "Something went wrong while indexing this file. Try again.")


def _ai_is_ready(cfg: ProviderConfig, stop: threading.Event) -> bool:
    """Waits for the local AI, which downloads its models on the very first start. Gives up when the
    user chooses another AI meanwhile: the documents behind this one must not wait as well.
    False if the server stops."""
    while not stop.is_set():
        ready, reason = providers.provider_status(cfg, embedding_only=True)
        if ready:
            return True
        with SessionLocal() as db:
            still_chosen = get_config(db).provider == cfg.provider
        if cfg.provider != "local" or not still_chosen:
            raise providers.ProviderError(reason)
        stop.wait(READY_CHECK)
    return False


def _next_batch(document_id: int) -> tuple[ProviderConfig, list[tuple[int, str]]] | None:
    """The next passages without a vector. None when there is nothing left to do."""
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is None or doc.status != "processing":  # deleted in the meantime
            return None
        # The model is fixed per document, even if the settings change while the job runs.
        cfg = replace(get_config(db), provider=doc.provider)
        if doc.provider == "openai":
            cfg = replace(cfg, openai_embed_model=doc.embed_model)
        rows = db.execute(
            select(Chunk.id, Chunk.content)
            .where(Chunk.document_id == document_id, Chunk.embedding.is_(None))
            .order_by(Chunk.chunk_index)
            .limit(providers.EMBED_BATCH[doc.provider])
        ).all()
        if rows:
            return cfg, [(row.id, row.content) for row in rows]
        doc.status, doc.error = "ready", None
        db.commit()
        return None


def _fail(document_id: int, message: str) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status, doc.error = "failed", message[:1000]
            db.commit()


def progress(db, document_ids: list[int]) -> dict[int, int]:
    """Percent of passages that already have a vector, per document."""
    if not document_ids:
        return {}
    rows = db.execute(
        select(Chunk.document_id, func.count(Chunk.embedding), func.count())
        .where(Chunk.document_id.in_(document_ids))
        .group_by(Chunk.document_id)
    )
    return {document_id: done * 100 // total for document_id, done, total in rows}
