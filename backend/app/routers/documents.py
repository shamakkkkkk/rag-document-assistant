import os

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.db import get_db
from app.dependencies import get_workspace, rate_limit
from app.models import Document
from app.schemas import DocumentOut, SampleOut
from app.services import ingestion, library, providers
from app.services.extraction import ExtractionError
from app.services.settings_store import ProviderConfig, get_config

router = APIRouter(prefix="/api", tags=["documents"])
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


def _to_out(db: Session, docs: list[Document]) -> list[DocumentOut]:
    cfg = get_config(db)
    percent = ingestion.progress(db, [doc.id for doc in docs if doc.status == "processing"])
    result = []
    for doc in docs:
        item = DocumentOut.model_validate(doc)
        item.progress = percent.get(doc.id, 0) if doc.status == "processing" else 100
        item.searchable = (doc.provider, doc.embed_model) == (cfg.provider, cfg.embed_model)
        result.append(item)
    return result


def _usable_config(db: Session) -> ProviderConfig:
    cfg = get_config(db)
    if cfg.provider != "local":  # the local AI gets ready by itself, and the indexing job waits for it
        ready, message = providers.provider_status(cfg)
        if not ready:
            raise HTTPException(503, message)
    return cfg


def _add(db: Session, workspace: str, filename: str, data: bytes) -> DocumentOut:
    cfg = _usable_config(db)
    library.delete_expired(db)
    try:
        doc = library.add_document(db, workspace, filename, data, cfg)
    except ExtractionError as exc:
        raise HTTPException(422, str(exc)) from exc
    except library.LibraryError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _to_out(db, [doc])[0]


def _own_document(document_id: int, workspace: str, db: Session) -> Document:
    doc = db.get(Document, document_id)
    if doc is None or doc.workspace != workspace:
        raise HTTPException(404, "Document not found.")
    return doc


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db), workspace: str = Depends(get_workspace)):
    query = select(Document).where(Document.workspace == workspace)
    return _to_out(db, list(db.scalars(query.order_by(Document.created_at.desc(), Document.id.desc()))))


@router.post(
    "/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("upload"))],
)
def upload_document(
    file: UploadFile = File(...), db: Session = Depends(get_db), workspace: str = Depends(get_workspace)
):
    """Upload a PDF or TXT file. It is searchable once its status is `ready`."""
    name = library.safe_filename(file.filename or "")
    if os.path.splitext(name)[1].lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Unsupported file type. Upload a .pdf or .txt file.")
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    return _add(db, workspace, name, data)


@router.post("/documents/{document_id}/index", response_model=DocumentOut, dependencies=[Depends(rate_limit("upload"))])
def reindex_document(document_id: int, db: Session = Depends(get_db), workspace: str = Depends(get_workspace)):
    """Index a document again: after an error, or to make it searchable with the current AI provider."""
    doc = _own_document(document_id, workspace, db)
    if doc.status == "processing":
        raise HTTPException(409, "This document is already being read.")
    try:
        library.reindex_document(db, doc, _usable_config(db))
    except library.LibraryError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _to_out(db, [doc])[0]


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, db: Session = Depends(get_db), workspace: str = Depends(get_workspace)):
    db.delete(_own_document(document_id, workspace, db))  # passages are removed by ON DELETE CASCADE
    db.commit()


@router.get("/samples", response_model=list[SampleOut])
def list_samples():
    """Example documents that come with the app."""
    return library.list_samples()


@router.post(
    "/samples/{sample_id}",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("upload"))],
)
def add_sample(sample_id: str, db: Session = Depends(get_db), workspace: str = Depends(get_workspace)):
    """Copy an example document into the library."""
    sample = library.read_sample(sample_id)
    if sample is None:
        raise HTTPException(404, "There is no sample with this id.")
    return _add(db, workspace, *sample)
