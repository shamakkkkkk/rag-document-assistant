import asyncio

from app.services.rag_core import (
    NOT_FOUND_TEXT,
    RETRY_NOTE,
    SYSTEM_PROMPT,
    Hit,
    build_user_prompt,
    generate_answer,
    standalone_question,
)
from tests.conftest import collect

PARIS = "Paris is the capital of France."


def hit(i=1, sim=0.9, text=PARIS, page=3):
    return Hit(chunk_id=i, document_id=1, filename="geo.pdf", page=page, content=text, similarity=sim)


def model(*replies):
    """A fake model that gives the replies one after another and records what it was asked."""
    calls = []

    async def stream(system, user):
        calls.append((system, user))
        for piece in replies[min(len(calls), len(replies)) - 1].split("|"):
            yield piece

    stream.calls = calls
    return stream


def answer(question, hits, stream):
    return collect(generate_answer(question, hits, stream))


def rewrite(question, history, stream):
    return asyncio.run(standalone_question(question, history, stream))


def test_prompt_contains_numbered_passages_and_question():
    prompt = build_user_prompt("Capital?", [hit(1), hit(2, page=None)])
    assert "[1] (file: geo.pdf, page 3)" in prompt
    assert "[2] (file: geo.pdf)" in prompt
    assert prompt.endswith("Question: Capital?")


def test_events_arrive_in_the_order_the_reader_needs():
    events = answer("Capital?", [hit()], model("Paris is the |capital |of France [1|]."))
    assert [event["type"] for event in events] == ["delta", "delta", "delta", "source", "delta", "done"]
    assert "".join(event["text"] for event in events if event["type"] == "delta") == events[-1]["answer"]


def test_result_has_the_cited_source_with_its_quote():
    berlin = hit(2, 0.8, text="Berlin is the capital of Germany.")
    *_, done = answer("Capital of France?", [berlin, hit()], model("Paris is the capital of France. [2]"))
    assert done["status"] == "answered"
    assert done["answer"] == "Paris is the capital of France. [1]"
    (source,) = done["sources"]
    assert source == {
        "number": 1,
        "document_id": 1,
        "filename": "geo.pdf",
        "page": 3,
        "text": PARIS,
        "quotes": [[0, len(PARIS)]],
    }


def test_not_found_stops_reading_the_model():
    async def stream(system, user):
        yield "NOT_FOUND"
        yield " "
        raise AssertionError("the model must be stopped after NOT_FOUND")

    (done,) = answer("q", [hit()], stream)
    assert done == {"type": "done", "status": "not_found", "answer": NOT_FOUND_TEXT, "sources": []}


def test_answer_that_cannot_be_linked_shows_closest_passages():
    *_, done = answer("q", [hit(i) for i in range(1, 6)], model("Да."))
    assert len(done["sources"]) == 3
    assert {source["number"] for source in done["sources"]} == {None}


def test_citation_only_answer_is_retried_then_succeeds():
    stream = model("[1]", "Paris is the capital. [1]")
    *_, done = answer("q", [hit()], stream)
    assert done["answer"] == "Paris is the capital. [1]"
    assert len(stream.calls) == 2 and stream.calls[1][1].endswith(RETRY_NOTE)


def test_citation_only_answer_twice_becomes_not_found():
    assert answer("q", [hit()], model("[1][2]"))[-1]["status"] == "not_found"


def test_first_question_is_searched_as_it_is():
    stream = model("unused")
    assert rewrite("Capital?", [], stream) == "Capital?"
    assert stream.calls == []


def test_follow_up_is_rewritten_with_the_conversation():
    stream = model('"What is the capital of Italy?"')
    history = [("What is the capital of France?", "Paris [1].")]
    assert rewrite("And of Italy?", history, stream) == "What is the capital of Italy?"
    system, user = stream.calls[0]
    assert system != SYSTEM_PROMPT
    assert "A: Paris." in user and user.endswith("Last question: And of Italy?")


def test_unusable_rewrite_falls_back_to_the_question():
    history = [("What is the capital of France?", "Paris.")]
    repeated = "what is the capital of France?"
    for reply in ("", "Rome is the capital.\nIt lies on the Tiber.", "blah " * 100, repeated):
        assert rewrite("And of Italy?", history, model(reply)) == "And of Italy?"
