import pytest

from tests.conftest import TEST_URL, wait_until_indexed

# The tables exactly as version 1 created them.
VERSION_1 = """
CREATE TABLE documents (
    id SERIAL PRIMARY KEY, filename VARCHAR(512) NOT NULL, size_bytes INTEGER NOT NULL,
    status VARCHAR(16) NOT NULL, error TEXT, provider VARCHAR(16) NOT NULL, embed_model VARCHAR(128) NOT NULL,
    page_count INTEGER, chunk_count INTEGER NOT NULL, created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL);
CREATE INDEX ix_documents_status ON documents (status);
CREATE TABLE chunks (
    id SERIAL PRIMARY KEY, document_id INTEGER NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL, page INTEGER, content TEXT NOT NULL, embedding VECTOR(768));
CREATE INDEX ix_chunks_document_id ON chunks (document_id);
CREATE TABLE settings (key VARCHAR(64) PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO documents (filename, size_bytes, status, provider, embed_model, chunk_count)
    VALUES ('old.pdf', 10, 'ready', 'local', 'nomic-embed-text', 1);
INSERT INTO chunks (document_id, chunk_index, page, content) VALUES (1, 0, 4, 'The capital of France is Paris.');
INSERT INTO settings VALUES ('provider', 'local');
"""


@pytest.mark.skipif(not TEST_URL, reason="TEST_DATABASE_URL is not set")
def test_a_version_1_database_keeps_its_documents(fakes):
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from app.db import engine
    from app.main import app

    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
        connection.execute(text("CREATE EXTENSION vector"))
        connection.execute(text(VERSION_1))
    engine.dispose()
    with TestClient(app) as client:
        (doc,) = client.get("/api/documents").json()
        assert doc["filename"] == "old.pdf" and doc["status"] == "ready"
        client.put("/api/settings", json={"provider": "openai", "openai_api_key": "sk-test"})
        client.post(f"/api/documents/{doc['id']}/index")  # the stored text can move to another model
        (doc,) = wait_until_indexed(client)
        assert doc["searchable"]
        answer = client.post("/api/chat", json={"question": "What is the capital of France?"}).json()
        assert answer["sources"][0]["page"] == 4


def test_tables_match_the_models(client):
    """Fails when a model changes without a migration."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db import Base, engine

    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
