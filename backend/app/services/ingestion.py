import logging
from dataclasses import replace

from app import config
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services import providers
from app.services.chunking import chunk_text
from app.services.extraction import ExtractionError, extract_pages
from app.services.settings_store import get_config

log = logging.getLogger(__name__)


def _fail(document_id: int, message: str) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if doc is not None:  # may have been deleted while processing
            doc.status = "failed"
            doc.error = message[:1000]
            db.commit()


def ingest_document(document_id: int, filename: str, data: bytes) -> None:
    """Background job: extract -> chunk -> embed -> store. Sets status ready/failed."""
    try:
        with SessionLocal() as db:
            doc = db.get(Document, document_id)
            if doc is None:
                return
            # Use the provider that was active at upload time, even if settings changed since.
            cfg = replace(get_config(db), provider=doc.provider)

            pages = extract_pages(filename, data)
            pieces: list[tuple[int | None, str]] = []
            for page_number, text in pages:
                for piece in chunk_text(text, config.CHUNK_SIZE, config.CHUNK_OVERLAP):
                    pieces.append((page_number, piece))
            if not pieces:
                raise ExtractionError(
                    "No extractable text found. Scanned/image-only PDFs are not supported (no OCR)."
                )

            vectors = providers.embed_texts(cfg, [p for _, p in pieces], "document")

            if db.get(Document, document_id) is None:  # deleted while embedding
                return
            db.add_all(
                Chunk(document_id=document_id, chunk_index=i, page=page, content=text, embedding=vec)
                for i, ((page, text), vec) in enumerate(zip(pieces, vectors))
            )
            doc.status = "ready"
            doc.error = None
            doc.chunk_count = len(pieces)
            doc.page_count = len(pages) if filename.lower().endswith(".pdf") else None
            db.commit()
    except (ExtractionError, providers.ProviderError) as exc:
        _fail(document_id, str(exc))
    except Exception as exc:
        log.exception("ingestion failed for document %s", document_id)
        _fail(document_id, f"Unexpected error while processing: {exc}")
