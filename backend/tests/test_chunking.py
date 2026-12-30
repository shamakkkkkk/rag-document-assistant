from itertools import pairwise

from app.services.chunking import chunk_text


def test_empty_and_short():
    assert chunk_text("   \n ") == []
    assert chunk_text("hello world") == ["hello world"]


def test_chunks_respect_size_and_cover_text():
    text = "Sentence number one is here. " * 200
    chunks = chunk_text(text, size=300, overlap=60)
    assert len(chunks) > 5
    assert all(len(c) <= 300 for c in chunks)
    assert chunks[0].startswith("Sentence number one")
    assert chunks[-1].endswith("here.")


def test_overlap_between_neighbours():
    text = " ".join(f"word{i}" for i in range(600))
    chunks = chunk_text(text, size=200, overlap=50)
    for a, b in pairwise(chunks):
        assert b.split()[0] in a.split()  # the next passage starts with a whole word of this one


def test_passages_start_and_end_with_whole_words():
    words = [f"word{i:04d}" for i in range(900)]
    for chunk in chunk_text(" ".join(words), size=1000, overlap=200):
        assert set(chunk.split()) <= set(words)


def test_passages_start_with_a_sentence_if_there_is_one():
    text = " ".join(f"This is sentence {i} of the text." for i in range(100))
    for chunk in chunk_text(text, size=300, overlap=80):
        assert chunk.startswith("This is") and chunk.endswith(".")


def test_no_word_is_lost():
    words = [f"w{i}" for i in range(2000)]
    joined = " ".join(w + ("." if i % 9 == 0 else "") for i, w in enumerate(words))
    found = {w.strip(".") for chunk in chunk_text(joined, 400, 0) for w in chunk.split()}
    assert found == set(words)


def test_long_text_without_boundaries_terminates():
    chunks = chunk_text("x" * 5000, size=1000, overlap=200)
    assert [len(c) for c in chunks][:5] == [1000] * 5
