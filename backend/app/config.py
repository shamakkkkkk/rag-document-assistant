"""Runtime configuration, read from environment variables (see .env.example)."""
import os

# All vectors are stored in one fixed-size column. nomic-embed-text produces 768
# dimensions natively; OpenAI text-embedding-3-* models are asked for 768 via the
# `dimensions` parameter. Embedding models with a different size are rejected.
EMBED_DIM = 768


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def normalize_database_url(url: str) -> str:
    """Hosted Postgres providers (Render, Neon, ...) give postgres:// or postgresql:// URLs."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


DATABASE_URL = normalize_database_url(_env("DATABASE_URL", "postgresql+psycopg2://rag:rag@localhost:5432/rag"))
# Browser origins allowed to call the API from another domain (e.g. a Vercel frontend), comma-separated.
CORS_ORIGINS = [o.strip().rstrip("/") for o in _env("CORS_ORIGINS", "").split(",") if o.strip()]
# Set to 0 on hosted deployments without the local AI (Render, etc.): hides and disables "Local AI".
LOCAL_AI_ENABLED = _env("LOCAL_AI_ENABLED", "1").lower() not in ("0", "false", "no")
MAX_UPLOAD_MB = int(_env("MAX_UPLOAD_MB", "20"))
CHUNK_SIZE = int(_env("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(_env("CHUNK_OVERLAP", "200"))
TOP_K = int(_env("TOP_K", "5"))
MIN_SIMILARITY_LOCAL = float(_env("MIN_SIMILARITY_LOCAL", "0.40"))
MIN_SIMILARITY_OPENAI = float(_env("MIN_SIMILARITY_OPENAI", "0.22"))
AUTO_PULL_MODELS = _env("AUTO_PULL_MODELS", "1").lower() not in ("0", "false", "no")
OPENAI_BASE_URL = _env("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

# Local AI (Ollama) is fully managed: it runs as a docker compose service and its models
# are downloaded automatically. It is intentionally NOT configurable from the UI.
OLLAMA_BASE_URL = _env("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/")
OLLAMA_CHAT_MODEL = _env("OLLAMA_CHAT_MODEL", "llama3.2")
OLLAMA_EMBED_MODEL = _env("OLLAMA_EMBED_MODEL", "nomic-embed-text")

# Defaults for the settings the user may change in the UI (stored in the database).
DEFAULT_SETTINGS = {
    "provider": _env("DEFAULT_PROVIDER", "local"),
    "openai_chat_model": _env("OPENAI_CHAT_MODEL", "gpt-4o-mini"),
    "openai_embed_model": _env("OPENAI_EMBED_MODEL", "text-embedding-3-small"),
}
ENV_OPENAI_API_KEY = _env("OPENAI_API_KEY", "")
