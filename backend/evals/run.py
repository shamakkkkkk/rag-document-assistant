"""Measures answer quality with the real AI provider.

    docker compose exec app python -m evals.run

Indexes the two sample documents in a separate workspace (your library isn't touched), asks every
question in questions.json through the same code the app uses and prints a scorecard. Run it after
changing the prompt, a model or the search. It is a small regression check, not a benchmark.
"""

import asyncio
import json
import re
import statistics
import sys
import threading
import time
from pathlib import Path

from sqlalchemy import delete

from app.db import SessionLocal
from app.main import init_database
from app.models import Document
from app.services import library, providers
from app.services.ingestion import index_document, queue
from app.services.rag import answer_events
from app.services.settings_store import get_config

WORKSPACE = "evaluation"
QUESTIONS = Path(__file__).with_name("questions.json")


def prepare() -> str:
    """Index the samples again, so the result always belongs to the current code and settings."""
    init_database()
    queue.submit = lambda document_id: index_document(document_id, threading.Event())  # wait for it
    with SessionLocal() as db:
        cfg = get_config(db)
        ready, message = providers.provider_status(cfg)
        if not ready:
            sys.exit(message)
        clean_up(db)
        for sample in library.list_samples():
            library.add_document(db, WORKSPACE, *library.read_sample(sample["id"]), cfg)
        failed = db.query(Document).filter_by(workspace=WORKSPACE, status="failed").first()
        if failed:
            sys.exit(failed.error)
    return f"{cfg.chat_model} + {cfg.embed_model}"


def clean_up(db) -> None:
    db.execute(delete(Document).where(Document.workspace == WORKSPACE))
    db.commit()


async def ask(case: dict) -> dict:
    history = [tuple(case["after"])] if "after" in case else []
    started, first_word = time.perf_counter(), None
    async for event in answer_events(WORKSPACE, case["question"], history):
        if event["type"] == "delta" and first_word is None:
            first_word = time.perf_counter() - started
    return {**event, "first_word": first_word, "seconds": time.perf_counter() - started}


def judge(case: dict, result: dict) -> dict[str, bool]:
    if "file" not in case:  # the documents don't say
        return {"refused": result["status"] == "not_found"}
    text = re.sub(r"\[\d+\]", "", result["answer"]).lower().replace("’", "'")

    def says(words: list[str]) -> bool:
        return any(re.search(rf"(?<!\w){re.escape(word.lower())}(?!\w)", text) for word in words)

    right = result["status"] == "answered" and says(case["expect"]) and not says(case.get("never", []))
    if not right:
        return {"answered": False}
    shown = {(source["filename"], source["page"]) for source in result["sources"]}
    right_pages = {(case["file"], page) for page in case["pages"]}
    complete = right_pages <= shown if case.get("every_page") else bool(right_pages & shown)
    return {"answered": True, "source": complete, "only right sources": shown <= right_pages}


def main() -> None:
    models = prepare()
    marks: dict[str, list[bool]] = {}
    times, first_words = [], []
    try:
        for case in json.loads(QUESTIONS.read_text(encoding="utf-8")):
            result = asyncio.run(ask(case))
            verdict = judge(case, result)
            for name, passed in verdict.items():
                marks.setdefault(name, []).append(passed)
            times.append(result["seconds"])
            if result["first_word"]:
                first_words.append(result["first_word"])
            print("ok  " if all(verdict.values()) else "FAIL", case["question"], flush=True)
            if not all(verdict.values()):
                pages = [f"{source['filename']} p. {source['page']}" for source in result["sources"]]
                print(f"       {result['answer']}\n       {', '.join(pages)}")
    finally:
        with SessionLocal() as db:
            clean_up(db)

    labels = {
        "answered": "Right answer",
        "source": "Shows the page with the fact",
        "only right sources": "Shows no other page",
        "refused": "Says so when the documents don't have the answer",
    }
    print(f"\n{models}")
    for name, label in labels.items():
        results = marks.get(name, [])  # nothing to say about the sources if every answer was wrong
        print(f"  {label:<50} {sum(results)}/{len(results)}")
    if first_words:
        print(f"  {'Seconds until the first word (median)':<50} {statistics.median(first_words):.1f}")
    print(f"  {'Seconds until the answer is complete (median)':<50} {statistics.median(times):.1f}")


if __name__ == "__main__":
    main()
