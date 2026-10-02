import os

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.db import get_db
from app.models import Document
from app.schemas import DocumentOut
from app.services import providers
from app.services.ingestion import ingest_document
from app.services.settings_store import get_config

router = APIRouter(prefix="/api/documents", tags=["documents"])
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


@router.get("", response_model=list[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    return db.scalars(select(Document).order_by(Document.created_at.desc(), Document.id.desc())).all()


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    name = os.path.basename(file.filename or "").strip()
    if os.path.splitext(name)[1].lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Unsupported file type. Upload a .pdf or .txt file.")

    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB.")
    if not data:
        raise HTTPException(400, "The file is empty.")

    cfg = get_config(db)
    ok, message = providers.provider_status(cfg)
    if not ok:
        raise HTTPException(400, message)

    doc = Document(
        filename=name,
        size_bytes=len(data),
        status="processing",
        provider=cfg.provider,
        embed_model=cfg.embed_model,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    background_tasks.add_task(ingest_document, doc.id, name, data)
    return doc


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    db.delete(doc)  # chunks are removed by ON DELETE CASCADE
    db.commit()
