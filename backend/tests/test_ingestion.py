"""The indexing job: resuming, retrying, switching models. Needs the test database."""

import threading
import time

import pytest
from sqlalchemy import func, select

from app.models import Chunk, Document
from app.services import ingestion, providers
from tests.conftest import fake_embed, upload, wait_until_indexed

LONG_TEXT = " ".join(f"Sentence {i} is about topic {i}." for i in range(1500)).encode()  # more than one batch


def counts(document_id):
    from app.db import SessionLocal

    with SessionLocal() as db:
        return db.execute(
            select(func.count(), func.count(Chunk.embedding)).where(Chunk.document_id == document_id)
        ).one()


def test_job_continues_where_a_restart_stopped_it(client, monkeypatch):
    batches = []

    def dies_after_one_batch(cfg, texts, *args, **kwargs):
        if batches:
            raise SystemExit  # like a killed process: no cleanup, no "failed" status
        batches.append(len(texts))
        return fake_embed(cfg, texts)

    monkeypatch.setattr(providers, "embed_texts", dies_after_one_batch)
    doc = upload(client, "long.txt", LONG_TEXT).json()
    while counts(doc["id"])[1] == 0:
        time.sleep(0.01)
    ingestion.queue.stop()
    total, done = counts(doc["id"])
    assert 0 < done < total
    (half_done,) = client.get("/api/documents").json()
    assert half_done["status"] == "processing" and half_done["progress"] == done * 100 // total

    embedded = []
    monkeypatch.setattr(
        providers, "embed_texts", lambda cfg, texts, *a, **k: embedded.extend(texts) or fake_embed(cfg, texts)
    )
    ingestion.queue.start()
    (finished,) = wait_until_indexed(client)
    assert finished["status"] == "ready" and finished["progress"] == 100
    assert len(embedded) == total - done  # nothing is paid for twice


def test_documents_left_behind_by_version_1_are_marked_failed(client):
    from app.db import SessionLocal

    with SessionLocal() as db:
        db.add(Document(filename="old.pdf", size_bytes=1, status="processing", provider="local", embed_model="m"))
        db.commit()
    ingestion.queue.stop()
    ingestion.queue.start()
    (doc,) = client.get("/api/documents").json()
    assert doc["status"] == "failed" and "restart" in doc["error"]
    assert client.post(f"/api/documents/{doc['id']}/index").status_code == 409  # there is no text to index


@pytest.fixture
def starting_ai(client, monkeypatch):
    """The first start: the local AI is still downloading its models. Set .ready to finish that."""

    class State:
        ready = False

    monkeypatch.setattr(ingestion, "READY_CHECK", 0.01)
    monkeypatch.setattr(providers, "local_status", lambda cfg, embedding_only=False: (State.ready, "Downloading (42%)"))
    return State


def test_files_can_be_added_while_the_models_are_downloading(client, starting_ai):
    assert upload(client).status_code == 201
    assert client.get("/api/documents").json()[0]["status"] == "processing"
    starting_ai.ready = True
    (doc,) = wait_until_indexed(client)
    assert doc["status"] == "ready"


def test_waiting_files_do_not_block_another_ai(client, starting_ai):
    for i in range(ingestion.WORKERS):
        upload(client, f"{i}.txt", f"file {i}".encode())
    client.put("/api/settings", json={"provider": "openai", "openai_api_key": "sk-test"})
    upload(client, "cloud.txt", b"for the cloud")
    docs = {doc["filename"]: doc for doc in wait_until_indexed(client)}
    assert docs["cloud.txt"]["status"] == "ready"
    assert docs["0.txt"]["status"] == "failed" and docs["0.txt"]["error"] == "Downloading (42%)"


def test_failed_document_can_be_retried(client, monkeypatch):
    def broken(*args, **kwargs):
        raise providers.ProviderError("The quota is used up.")

    monkeypatch.setattr(providers, "embed_texts", broken)
    upload(client)
    (doc,) = wait_until_indexed(client)
    assert doc["status"] == "failed" and doc["error"] == "The quota is used up."

    monkeypatch.setattr(providers, "embed_texts", fake_embed)
    assert client.post(f"/api/documents/{doc['id']}/index").json()["status"] == "processing"
    (doc,) = wait_until_indexed(client)
    assert doc["status"] == "ready" and doc["error"] is None


def test_unexpected_errors_do_not_leak_details(client, monkeypatch):
    monkeypatch.setattr(providers, "embed_texts", lambda *a, **k: 1 / 0)
    upload(client)
    (doc,) = wait_until_indexed(client)
    assert doc["status"] == "failed" and "division" not in doc["error"]


def test_reindexing_after_a_change_of_provider(client):
    upload(client)
    wait_until_indexed(client)
    client.put("/api/settings", json={"provider": "openai", "openai_api_key": "sk-test"})
    (doc,) = client.get("/api/documents").json()
    assert doc["searchable"] is False
    assert client.post("/api/chat", json={"question": "Capital of France?"}).json()["status"] == "no_documents"

    client.post(f"/api/documents/{doc['id']}/index")
    (doc,) = wait_until_indexed(client)
    assert doc["searchable"] is True and doc["provider"] == "openai"
    assert client.post("/api/chat", json={"question": "Capital of France?"}).json()["status"] == "answered"


def test_model_is_fixed_when_the_settings_change_during_the_job(client, monkeypatch):
    client.put("/api/settings", json={"provider": "openai", "openai_api_key": "sk-test"})
    used = []

    def switch_model(cfg, texts, *args, **kwargs):
        used.append(cfg.openai_embed_model)
        client.put("/api/settings", json={"openai_embed_model": "text-embedding-3-large"})
        return fake_embed(cfg, texts)

    monkeypatch.setattr(providers, "embed_texts", switch_model)
    upload(client, "long.txt", LONG_TEXT)
    (doc,) = wait_until_indexed(client)
    assert len(used) > 1 and set(used) == {doc["embed_model"]} == {"text-embedding-3-small"}


def test_document_deleted_during_the_job(client, monkeypatch, caplog):
    started, deleted = threading.Event(), threading.Event()

    def slow(cfg, texts, *args, **kwargs):
        started.set()
        deleted.wait(5)
        return fake_embed(cfg, texts)

    monkeypatch.setattr(providers, "embed_texts", slow)
    doc = upload(client).json()
    assert started.wait(5)
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    deleted.set()
    ingestion.queue.stop()
    ingestion.queue.start()
    assert client.get("/api/documents").json() == []
    assert counts(doc["id"]) == (0, 0)
    assert "indexing failed" not in caplog.text


def test_document_deleted_at_the_last_moment(client, monkeypatch, caplog):
    """After the last look at the document, before it is marked as ready."""
    read_settings, looks = ingestion.get_config, []

    def delete_during_the_last_look(db):
        looks.append(db)
        if len(looks) == 2:
            client.delete(f"/api/documents/{doc['id']}")
        return read_settings(db)

    release = threading.Event()
    monkeypatch.setattr(
        providers, "embed_texts", lambda cfg, texts, *a, **k: release.wait(5) and fake_embed(cfg, texts)
    )
    monkeypatch.setattr(ingestion, "get_config", delete_during_the_last_look)
    doc = upload(client).json()
    release.set()
    while len(looks) < 2:
        time.sleep(0.01)
    ingestion.queue.stop()
    ingestion.queue.start()
    assert client.get("/api/documents").json() == []
    assert "indexing failed" not in caplog.text


def test_many_uploads_do_not_block_the_app(client, monkeypatch):
    """Every job used to keep a database connection while the model worked. The 16th one had to wait,
    and with it every other request."""
    from app.db import engine

    release = threading.Event()
    monkeypatch.setattr(
        providers, "embed_texts", lambda cfg, texts, *a, **k: release.wait(10) and fake_embed(cfg, texts)
    )
    try:
        for i in range(20):
            assert upload(client, f"{i}.txt", f"text number {i}".encode()).status_code == 201
        assert engine.pool.checkedout() == 0
        assert len(client.get("/api/documents").json()) == 20
    finally:
        release.set()
    assert {doc["status"] for doc in wait_until_indexed(client)} == {"ready"}
