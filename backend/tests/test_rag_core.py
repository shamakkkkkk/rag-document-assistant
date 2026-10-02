from app.services.rag_core import (
    NOT_FOUND_TEXT,
    Hit,
    answer_from_hits,
    build_user_prompt,
    cited_numbers,
    has_content,
    is_not_found,
    strip_citations,
)


def hit(i, sim, text="Paris is the capital of France.", page=3):
    return Hit(chunk_id=i, document_id=1, filename="geo.pdf", page=page, content=text, similarity=sim)


def test_is_not_found_variants():
    assert is_not_found("NOT_FOUND")
    assert is_not_found("  not_found. ")
    assert is_not_found("`NOT_FOUND`")
    assert not is_not_found("The answer is Paris [1].")


def test_cited_numbers():
    assert cited_numbers("A [1] and B [2, 3][5]") == {1, 2, 3, 5}
    assert cited_numbers("no citations") == set()


def test_strip_citations():
    assert strip_citations("Paris is the capital [1]. Rome too [2, 3].") == "Paris is the capital. Rome too."
    assert strip_citations("[1][2]") == ""


def test_has_content():
    assert has_content("TypeScript")
    assert has_content("Привет")
    assert not has_content("  .  ")
    assert not has_content("")


def test_prompt_contains_numbered_passages_and_question():
    prompt = build_user_prompt("Capital?", [hit(1, 0.8), hit(2, 0.7, page=None)])
    assert "[1] (file: geo.pdf, page 3)" in prompt
    assert "[2] (file: geo.pdf)" in prompt
    assert prompt.endswith("Question: Capital?")


def test_below_threshold_does_not_call_llm():
    def boom(system, user):
        raise AssertionError("LLM must not be called")

    result = answer_from_hits("q", [hit(1, 0.1)], 0.4, boom)
    assert result == {"status": "not_found", "answer": NOT_FOUND_TEXT, "sources": []}


def test_llm_not_found_sentinel():
    assert answer_from_hits("q", [hit(1, 0.9)], 0.4, lambda s, u: "NOT_FOUND")["status"] == "not_found"


def test_answer_has_no_citation_markers_and_only_cited_sources():
    hits = [hit(1, 0.9), hit(2, 0.8, text="Berlin is in Germany.")]
    result = answer_from_hits("q", hits, 0.4, lambda s, u: "Paris is the capital. [1]")
    assert result["status"] == "answered"
    assert result["answer"] == "Paris is the capital."
    assert "[" not in result["answer"]
    assert [s["text"] for s in result["sources"]] == ["Paris is the capital of France."]
    assert set(result["sources"][0]) == {"document_id", "filename", "page", "text"}


def test_answer_without_citation_shows_top_sources():
    hits = [hit(i, 0.9 - i / 100) for i in range(1, 6)]
    result = answer_from_hits("q", hits, 0.4, lambda s, u: "Paris.")
    assert len(result["sources"]) == 3


def test_citation_only_answer_is_retried_then_succeeds():
    replies = iter(["[1]", "Paris is the capital. [1]"])
    calls = []

    def chat(system, user):
        calls.append(user)
        return next(replies)

    result = answer_from_hits("q", [hit(1, 0.9)], 0.4, chat)
    assert result["status"] == "answered" and result["answer"] == "Paris is the capital."
    assert len(calls) == 2 and "plain sentences" in calls[1]


def test_citation_only_answer_twice_becomes_not_found():
    result = answer_from_hits("q", [hit(1, 0.9)], 0.4, lambda s, u: "[1][2]")
    assert result["status"] == "not_found"


def test_empty_hits():
    assert answer_from_hits("q", [], 0.4, lambda s, u: "x")["status"] == "not_found"
