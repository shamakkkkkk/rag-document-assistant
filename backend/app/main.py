import logging
import time
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError

from app import config
from app.db import SessionLocal, engine
from app.routers import chat, documents, settings, stats
from app.services import library, model_manager
from app.services.ingestion import queue
from app.services.providers import ProviderError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request to the AI service is noise
log = logging.getLogger("app")

BACKEND_DIR = Path(__file__).resolve().parent.parent


def init_database(retries: int = 30) -> None:
    """Wait for PostgreSQL, then bring the tables up to date."""
    alembic = AlembicConfig()
    alembic.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    for attempt in range(1, retries + 1):
        try:
            with engine.begin() as connection:
                alembic.attributes["connection"] = connection
                command.upgrade(alembic, "head")
            return
        except OperationalError:
            if attempt == retries:
                raise
            log.warning("Database not ready, trying again...")
            time.sleep(1)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    with SessionLocal() as db:
        library.delete_expired(db)
    queue.start()
    stop_downloader = model_manager.start()
    try:
        yield
    finally:
        if stop_downloader is not None:
            stop_downloader.set()
        queue.stop()


app = FastAPI(
    title="Document Assistant API",
    description="Ask questions about your own documents and get answers with their exact sources.",
    version="2.0.0",
    lifespan=lifespan,
    max_body_size=(config.MAX_UPLOAD_MB + 1) * 1024 * 1024,  # the largest file and the form around it
)
app.add_middleware(GZipMiddleware)  # leaves answers alone, because they are streamed
if config.CORS_ORIGINS:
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


@app.head("/api/health", include_in_schema=False)
@app.get("/api/health", tags=["health"])
def health():
    """Doesn't touch the database on purpose: hosts call this every few seconds, and that would keep
    a serverless database (Neon) awake and use up its free compute hours."""
    return {"status": "ok"}


@app.exception_handler(ProviderError)
async def provider_error_handler(_: Request, exc: ProviderError):
    return JSONResponse(status_code=502, content={"detail": str(exc)})


def mount_frontend(application: FastAPI, directory: Path) -> bool:
    """Serve the built React app from the API, so that one container is enough.

    Must run after all API routes are registered: these routes catch everything else.
    Does nothing when the app hasn't been built (during development, where Vite serves it).
    """
    index = directory / "index.html"
    if not index.is_file():
        return False
    page = index.read_text(encoding="utf-8")

    class HashedAssets(StaticFiles):
        """File names contain a hash of the content, so browsers may keep them forever."""

        def file_response(self, *args, **kwargs):
            response = super().file_response(*args, **kwargs)
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response

    if (directory / "assets").is_dir():
        application.mount("/assets", HashedAssets(directory=directory / "assets"), name="assets")

    @application.head("/{path:path}", include_in_schema=False)
    @application.get("/{path:path}", include_in_schema=False)
    def frontend(path: str, request: Request):
        if path.startswith("api/") or "\0" in path:
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        file = (directory / path).resolve()
        if path and file.is_file() and file.is_relative_to(directory.resolve()) and file != index.resolve():
            return StaticFiles(directory=directory).file_response(file, file.stat(), request.scope)
        # Any other address is a page of the React app. Link previews need an absolute image address.
        image = escape(f"{request.base_url}preview.png")
        html = page.replace('content="/preview.png"', f'content="{image}"')
        return HTMLResponse(html, headers={"Cache-Control": "no-cache"})

    return True


mount_frontend(app, BACKEND_DIR / "static")
