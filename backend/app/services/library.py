"""Adding documents to a library and building their search index."""

import hashlib
import json
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import config
from app.models import DEFAULT_WORKSPACE, Chunk, Document
from app.services.chunking import chunk_text
from app.services.extraction import NO_TEXT, ExtractionError, extract_pages
from app.services.ingestion import queue
from app.services.settings_store import ProviderConfig

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples"


class LibraryError(Exception):
    """The request can't be carried out. The message is written for the user."""


def safe_filename(name: str) -> str:
    """The bare file name, without control characters, short enough to store and to show."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", os.path.basename(name.replace("\\", "/"))).strip()
    stem, extension = os.path.splitext(name)
    return stem[: 200 - len(extension)] + extension


def _check_library(db: Session, workspace: str, content_hash: str) -> None:
    """Is the file new, and is there room for it?"""
    twin = db.scalar(select(Document).where(Document.workspace == workspace, Document.content_hash == content_hash))
    if twin is not None:
        raise LibraryError(f"This file is already in your library as “{twin.filename}”.")
    if config.DEMO_MODE:
        count = db.scalar(select(func.count(Document.id)).where(Document.workspace == workspace))
        if count >= config.DEMO_MAX_DOCUMENTS:
            raise LibraryError(f"This demo holds {config.DEMO_MAX_DOCUMENTS} files. Delete one to add another.")


def add_document(db: Session, workspace: str, filename: str, data: bytes, cfg: ProviderConfig) -> Document:
    """Store the text of a file and queue it for indexing."""
    content_hash = hashlib.sha256(data).hexdigest()
    _check_library(db, workspace, content_hash)
    db.commit()  # reading a long PDF takes seconds: give the connection back until then

    pages = extract_pages(filename, data)
    chunks = [
        (page, text) for page, content in pages for text in chunk_text(content, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    ]
    if not chunks:
        raise ExtractionError(NO_TEXT)
    if config.DEMO_MODE and len(chunks) > config.DEMO_MAX_PASSAGES:
        raise LibraryError("This file is too long for the public demo. Try one with up to about 150 pages.")

    doc = Document(
        workspace=workspace,
        filename=filename,
        size_bytes=len(data),
        content_hash=content_hash,
        status="processing",
        provider=cfg.provider,
        embed_model=cfg.embed_model,
        page_count=len(pages) if pages[0][0] else None,
        chunk_count=len(chunks),
    )
    doc.chunks = [Chunk(chunk_index=i, page=page, content=text) for i, (page, text) in enumerate(chunks)]
    # Check again: other uploads may have been faster. The lock lets one at a time into each library
    # and is released by the commit.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(workspace))))
    _check_library(db, workspace, content_hash)
    db.add(doc)
    db.commit()
    queue.submit(doc.id)
    return doc


def reindex_document(db: Session, doc: Document, cfg: ProviderConfig) -> None:
    """Retry a failed document, or move it to the current AI provider. The text is already stored,
    so the file doesn't have to be uploaded again."""
    if not doc.chunk_count:
        raise LibraryError("The text of this file was not saved. Delete it and upload it again.")
    if (doc.provider, doc.embed_model) != (cfg.provider, cfg.embed_model):
        db.execute(update(Chunk).where(Chunk.document_id == doc.id).values(embedding=None))
        doc.provider, doc.embed_model = cfg.provider, cfg.embed_model
    doc.status, doc.error = "processing", None
    db.commit()
    queue.submit(doc.id)


def delete_expired(db: Session) -> None:
    """Public demo only: remove visitors' files after a while. The free database is small."""
    if config.DEMO_MODE:
        limit = datetime.now(UTC) - timedelta(days=config.DEMO_KEEP_DAYS)
        db.execute(delete(Document).where(Document.workspace != DEFAULT_WORKSPACE, Document.created_at < limit))
        db.commit()


# --------------------------------------------------------------------------- bundled samples


def list_samples() -> list[dict]:
    """Documents that can be added with one click, described in samples/samples.json."""
    try:
        return json.loads((SAMPLES_DIR / "samples.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def read_sample(sample_id: str) -> tuple[str, bytes] | None:
    for sample in list_samples():
        if sample["id"] == sample_id:
            return sample["filename"], (SAMPLES_DIR / sample["filename"]).read_bytes()
    return None
