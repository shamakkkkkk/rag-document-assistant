"""Pure unit tests always run. API tests need Postgres+pgvector: set TEST_DATABASE_URL."""
import os

os.environ["AUTO_PULL_MODELS"] = "0"  # never start the background model downloader in tests

TEST_URL = os.environ.get("TEST_DATABASE_URL")

if TEST_URL:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    os.environ["DATABASE_URL"] = TEST_URL  # must happen before app.* is imported
    _url = make_url(TEST_URL)
    _admin = create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with _admin.connect() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": _url.database}).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{_url.database}"'))
    _admin.dispose()
