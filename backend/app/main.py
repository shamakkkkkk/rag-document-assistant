import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text

from app import config
from app.db import Base, SessionLocal, engine
from app.models import Document
from app.routers import chat, documents, settings, stats
from app.services import model_manager
from app.services.providers import ProviderError

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("app")


def init_database(retries: int = 30) -> None:
    for attempt in range(1, retries + 1):
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            break
        except Exception as exc:
            if attempt == retries:
                raise
            log.warning("Database not ready (%s), retrying...", type(exc).__name__)
            time.sleep(1)
    Base.metadata.create_all(engine)

    # Jobs interrupted by a restart can never finish: mark them failed instead of "processing" forever.
    with SessionLocal() as db:
        for doc in db.scalars(select(Document).where(Document.status == "processing")):
            doc.status = "failed"
            doc.error = "Processing was interrupted by a server restart. Delete and upload again."
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    stop_downloader = model_manager.start()
    try:
        yield
    finally:
        if stop_downloader is not None:
            stop_downloader.set()


app = FastAPI(title="RAG Document Assistant", lifespan=lifespan)
if config.CORS_ORIGINS:  # only needed when the frontend is hosted on another domain
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(settings.router)
app.include_router(stats.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.exception_handler(ProviderError)
async def provider_error_handler(_: Request, exc: ProviderError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


def mount_frontend(application: FastAPI, directory: Path) -> bool:
    """Serve the built React app from the API (hosted single-image deployment).

    Must run after all API routes are registered: the mount at "/" catches everything else.
    Does nothing when the directory does not exist (e.g. Docker Compose, where nginx serves it).
    """
    if not directory.is_dir():
        return False
    application.mount("/", StaticFiles(directory=directory, html=True), name="frontend")
    return True


mount_frontend(app, Path(__file__).resolve().parent.parent / "static")
