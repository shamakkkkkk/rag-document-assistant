from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    size_bytes: int
    status: str
    error: str | None
    provider: str
    embed_model: str
    page_count: int | None
    chunk_count: int
    created_at: datetime


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class SourceOut(BaseModel):
    document_id: int
    filename: str
    page: int | None
    text: str


class ChatResponse(BaseModel):
    status: str  # answered | not_found | no_documents
    answer: str
    sources: list[SourceOut]


class SettingsOut(BaseModel):
    provider: str
    local_ai_enabled: bool
    local_chat_model: str  # read-only: the local AI is managed automatically
    local_embed_model: str
    openai_chat_model: str
    openai_embed_model: str
    openai_api_key_set: bool
    openai_api_key_masked: str
    openai_api_key_source: str  # "ui" | "env" | ""


class SettingsUpdate(BaseModel):
    provider: str | None = None
    openai_chat_model: str | None = None
    openai_embed_model: str | None = None
    openai_api_key: str | None = None
    clear_openai_api_key: bool = False


class CheckOut(BaseModel):
    name: str
    ok: bool
    detail: str


class TestResult(BaseModel):
    ok: bool
    message: str
    checks: list[CheckOut]


class LocalStatus(BaseModel):
    ready: bool
    message: str


class StatsOut(BaseModel):
    documents_total: int
    documents_ready: int
    documents_processing: int
    documents_failed: int
    chunks_total: int
    provider: str
    chat_model: str
    embed_model: str
    provider_ready: bool
    provider_message: str
    searchable_documents: int
