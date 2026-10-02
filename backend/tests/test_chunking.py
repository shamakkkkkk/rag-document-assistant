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
    for a, b in zip(chunks, chunks[1:]):
        assert b.split()[0] in a  # neighbour starts inside the previous chunk


def test_long_text_without_boundaries_terminates():
    chunks = chunk_text("x" * 5000, size=1000, overlap=200)
    assert [len(c) for c in chunks][:5] == [1000] * 5
