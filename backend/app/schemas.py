from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    size_bytes: int
    status: str  # processing | ready | failed
    error: str | None
    provider: str
    embed_model: str
    page_count: int | None
    chunk_count: int
    created_at: datetime
    progress: int = 100  # percent indexed
    searchable: bool = True  # false: indexed by another model, re-index to use it


class Turn(BaseModel):
    question: str = Field(max_length=2000)
    answer: str = Field(max_length=8000)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default=[], max_length=20, description="Earlier turns, oldest first")
    document_ids: list[int] | None = Field(default=None, max_length=100, description="Search only these documents")


class SourceOut(BaseModel):
    number: int | None  # the number used in the answer; null if the passage isn't cited
    document_id: int
    filename: str
    page: int | None
    text: str
    quotes: list[tuple[int, int]]  # start and end of the sentences in `text` that support the answer


class ChatResponse(BaseModel):
    status: str  # answered | not_found | no_documents
    answer: str
    sources: list[SourceOut]


class SampleOut(BaseModel):
    id: str
    filename: str
    title: str
    description: str
    questions: list[str]


class SettingsOut(BaseModel):
    provider: str
    local_ai_enabled: bool
    local_chat_model: str  # read-only: the local AI is managed automatically
    local_embed_model: str
    cloud_name: str  # who receives the text when provider is "openai", e.g. "OpenAI" or "Google Gemini"
    openai_chat_model: str
    openai_embed_model: str
    openai_api_key_set: bool
    openai_api_key_masked: str
    openai_api_key_source: str  # "ui" | "env" | ""
    read_only: bool  # public demo


class SettingsUpdate(BaseModel):
    provider: str | None = None
    openai_chat_model: str | None = Field(default=None, max_length=128)
    openai_embed_model: str | None = Field(default=None, max_length=128)
    openai_api_key: str | None = Field(default=None, max_length=512)
    clear_openai_api_key: bool = False


class CheckOut(BaseModel):
    name: str
    ok: bool
    detail: str


class TestResult(BaseModel):
    ok: bool
    message: str
    checks: list[CheckOut]


class StatsOut(BaseModel):
    documents_total: int
    documents_ready: int
    documents_processing: int
    documents_failed: int
    chunks_total: int
    provider: str
    provider_name: str
    chat_model: str
    embed_model: str
    provider_ready: bool
    provider_message: str
    searchable_documents: int
    max_upload_mb: int
    demo: bool
    demo_keep_days: int
    source_url: str
