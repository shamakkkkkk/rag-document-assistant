"""Unit tests always run. Tests with the `client` or `database` fixture need PostgreSQL with
pgvector: set TEST_DATABASE_URL (see README, "Tests"). The AI providers are replaced by
deterministic fakes, so no model and no API key is needed."""

import asyncio
import hashlib
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

os.environ["AUTO_PULL_MODELS"] = "0"  # never start the background model downloader in tests
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"  # nothing answers here, even while the app is running

TEST_URL = os.environ.get("TEST_DATABASE_URL")

if TEST_URL:
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    os.environ["DATABASE_URL"] = TEST_URL  # must happen before app.* is imported
    _url = make_url(TEST_URL)
    if not _url.database.endswith("_test"):  # the database is deleted before every run
        raise pytest.UsageError("TEST_DATABASE_URL must point to a database whose name ends with _test")
    _admin = create_engine(_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with _admin.connect() as _connection:
        _connection.execute(text(f'DROP DATABASE IF EXISTS "{_url.database}" WITH (FORCE)'))
        _connection.execute(text(f'CREATE DATABASE "{_url.database}"'))
    _admin.dispose()


def fake_embed(cfg, texts, kind="document", retry_waits=(), sleep=None):
    """Texts that share words get similar vectors, like with a real model but predictable."""
    vectors = []
    for content in texts:
        vector = [0.0] * 768
        for word in re.findall(r"\w+", content.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % 768] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        vectors.append([x / norm for x in vector])
    return vectors


async def fake_chat(cfg, system, user):
    from app.services.rag_core import REWRITE_PROMPT

    if system == REWRITE_PROMPT:
        reply = "What is the capital of France?"
    elif "Paris" in user:
        reply = "The capital of France is Paris. [1]"
    else:
        reply = "NOT_FOUND"
    for piece in re.findall(r".{1,3}", reply):  # small pieces, like a real stream
        yield piece


def collect(stream):
    """Everything an asynchronous generator yields, as a list."""

    async def read():
        return [item async for item in stream]

    return asyncio.run(read())


@pytest.fixture
def fakes(monkeypatch):
    from app.services import providers

    monkeypatch.setattr(providers, "embed_texts", fake_embed)
    monkeypatch.setattr(providers, "stream_chat", fake_chat)
    monkeypatch.setattr(providers, "local_status", lambda cfg, embedding_only=False: (True, "Local AI is ready."))
    return providers


@pytest.fixture
def client(fakes):
    """The running app with an empty library and default settings."""
    if not TEST_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from app.db import engine
    from app.main import app, init_database

    init_database()
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE documents, chunks, settings RESTART IDENTITY"))
    with TestClient(app) as test_client:
        yield test_client


def upload(client, name="geo.txt", content=b"The capital of France is Paris. France is in Europe.", **kwargs):
    return client.post("/api/documents", files={"file": (name, content, "text/plain")}, **kwargs)


def upload_together(client, monkeypatch, files, **kwargs):
    """Uploads that pass the first check at the same moment, before any of them is stored."""
    from app.services import library

    everyone_is_reading, read = threading.Barrier(len(files)), library.extract_pages

    def extract_pages(*args):
        everyone_is_reading.wait(5)
        return read(*args)

    monkeypatch.setattr(library, "extract_pages", extract_pages)
    with ThreadPoolExecutor(len(files)) as pool:
        uploads = [pool.submit(upload, client, name, content, **kwargs) for name, content in files]
    return sorted(done.result().status_code for done in uploads)


def wait_until_indexed(client, **kwargs):
    for _ in range(200):
        docs = client.get("/api/documents", **kwargs).json()
        if all(doc["status"] != "processing" for doc in docs):
            return docs
        time.sleep(0.02)
    raise AssertionError(f"still processing: {docs}")
