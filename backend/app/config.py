"""Runtime configuration, read from environment variables (see .env.example)."""

import os
from urllib.parse import urlparse

# All vectors are stored in one fixed-size column. embeddinggemma and nomic-embed-text produce 768
# dimensions natively; OpenAI text-embedding-3-* models are asked for 768 via the
# `dimensions` parameter. Embedding models with a different size are rejected.
EMBED_DIM = 768

# A passage has to be at least this similar to the question (cosine similarity, 0 to 1), otherwise
# the model isn't asked at all. Every embedding model has its own scale, so the limit belongs to
# the model. The local values are measured with evals/run.py: unrelated questions score below
# them, questions the documents can answer well above. The value for unknown models is low on
# purpose: letting a question through costs one request, blocking a good one loses the answer.
MIN_SIMILARITY = {
    "embeddinggemma": 0.20,
    "nomic-embed-text": 0.50,
    "text-embedding-3-small": 0.22,
    "text-embedding-3-large": 0.22,
}
MIN_SIMILARITY_UNKNOWN_MODEL = 0.15


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default  # pasted values often end with a line break


def _flag(name: str, default: bool) -> bool:
    return _env(name, "1" if default else "0").lower() not in ("0", "false", "no", "off")


def normalize_database_url(url: str) -> str:
    """Hosted Postgres providers (Render, Neon, ...) give postgres:// or postgresql:// URLs, sometimes
    as a command to copy: psql 'postgresql://...'"""
    url = url.strip().removeprefix("psql ").strip(" '\"")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix) :]
    return url


def cloud_name_for(base_url: str) -> str:
    """Who really receives the text. The "openai" provider works with any OpenAI-compatible API,
    so the name shown to the user has to follow the configured address."""
    host = urlparse(base_url).hostname or ""
    known = {"api.openai.com": "OpenAI", "generativelanguage.googleapis.com": "Google Gemini"}
    return known.get(host, host or "Cloud AI")


def min_similarity_for(embed_model: str) -> float:
    if MIN_SIMILARITY_OVERRIDE:
        return float(MIN_SIMILARITY_OVERRIDE)
    return MIN_SIMILARITY.get(embed_model.split(":")[0], MIN_SIMILARITY_UNKNOWN_MODEL)


DATABASE_URL = normalize_database_url(_env("DATABASE_URL", "postgresql+psycopg2://rag:rag@localhost:5432/rag"))
# Only needed when the frontend is hosted on another domain (e.g. Vercel): its addresses, comma-separated.
CORS_ORIGINS = [o.strip().rstrip("/") for o in _env("CORS_ORIGINS", "").split(",") if o.strip()]
# Set to 0 on hosted deployments without the local AI (Render, etc.): hides and disables "Local AI".
LOCAL_AI_ENABLED = _flag("LOCAL_AI_ENABLED", True)

MAX_UPLOAD_MB = int(_env("MAX_UPLOAD_MB", "20"))
CHUNK_SIZE = int(_env("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(_env("CHUNK_OVERLAP", "200"))
TOP_K = int(_env("TOP_K", "5"))
MIN_SIMILARITY_OVERRIDE = _env("MIN_SIMILARITY")

AUTO_PULL_MODELS = _flag("AUTO_PULL_MODELS", True)
OPENAI_BASE_URL = _env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
CLOUD_NAME = cloud_name_for(OPENAI_BASE_URL)

# Local AI (Ollama) is fully managed: it runs as a docker compose service and its models
# are downloaded automatically. It is intentionally NOT configurable from the UI.
OLLAMA_BASE_URL = _env("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")
OLLAMA_CHAT_MODEL = _env("OLLAMA_CHAT_MODEL", "llama3.2")
OLLAMA_EMBED_MODEL = _env("OLLAMA_EMBED_MODEL", "embeddinggemma")

# Public demo (see README, "Put it online for free"): settings are read-only, every browser gets its own
# private library, requests are rate-limited and files are deleted after a while.
DEMO_MODE = _flag("DEMO_MODE", False)
DEMO_KEEP_DAYS = int(_env("DEMO_KEEP_DAYS", "7"))
DEMO_MAX_DOCUMENTS = int(_env("DEMO_MAX_DOCUMENTS", "10"))
DEMO_MAX_PASSAGES = int(_env("DEMO_MAX_PASSAGES", "500"))  # per file, about 150 pages
# Per visitor and minute, and per day for all visitors together: that is the most the AI can cost.
DEMO_QUESTIONS_PER_MINUTE = int(_env("DEMO_QUESTIONS_PER_MINUTE", "10"))
DEMO_QUESTIONS_PER_DAY = int(_env("DEMO_QUESTIONS_PER_DAY", "300"))
DEMO_UPLOADS_PER_MINUTE = int(_env("DEMO_UPLOADS_PER_MINUTE", "10"))
DEMO_UPLOADS_PER_DAY = int(_env("DEMO_UPLOADS_PER_DAY", "100"))
# The header in which the host's proxy puts the visitor's address. X-Forwarded-For is no proof of it:
# visitors can send that one themselves. Render is behind Cloudflare, which refuses forged values.
CLIENT_IP_HEADER = _env("CLIENT_IP_HEADER", "CF-Connecting-IP" if _env("RENDER") else "")

# Address of the source code, linked in the sidebar. Render tells which GitHub repository it has built.
_repository = _env("RENDER_GIT_REPO_SLUG")
SOURCE_URL = _env("SOURCE_URL", f"https://github.com/{_repository}" if _repository else "")

# Defaults for the settings the user may change in the UI (stored in the database).
DEFAULT_SETTINGS = {
    "provider": _env("DEFAULT_PROVIDER", "local"),
    "openai_chat_model": _env("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
    "openai_embed_model": _env("OPENAI_EMBED_MODEL", "text-embedding-3-small"),
}
ENV_OPENAI_API_KEY = _env("OPENAI_API_KEY", "")
