from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import EMBED_DIM
from app.db import Base

DEFAULT_WORKSPACE = "default"


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whose library the document belongs to. Always "default", except in the public demo,
    # where every browser has its own (see app/dependencies.py).
    workspace: Mapped[str] = mapped_column(
        String(64), default=DEFAULT_WORKSPACE, server_default=DEFAULT_WORKSPACE, index=True
    )
    filename: Mapped[str] = mapped_column(String(512))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)  # SHA-256, finds duplicates
    # processing | ready | failed
    status: Mapped[str] = mapped_column(String(16), default="processing", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Which provider/model produced the embeddings. Vectors from different models
    # are not comparable, so search only uses documents matching the active settings.
    provider: Mapped[str] = mapped_column(String(16))
    embed_model: Mapped[str] = mapped_column(String(128))
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chunks: Mapped[list["Chunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    # Empty until the indexing job has processed this passage (see services/ingestion.py).
    embedding = mapped_column(Vector(EMBED_DIM), nullable=True)

    document: Mapped[Document] = relationship(back_populates="chunks")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
