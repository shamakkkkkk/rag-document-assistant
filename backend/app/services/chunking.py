import re

SENTENCE_START = re.compile(r"(?<=[.!?…])\s+|\n+")
WORD_START = re.compile(r"\s+")


def normalize(text: str) -> str:
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cut(text: str, start: int, size: int) -> int:
    """Where a passage that starts at `start` should end: after a paragraph, line or sentence if one
    ends in the last 40% of the passage, otherwise between two words."""
    end = start + size
    if end >= len(text):
        return len(text)
    window_start = start + int(size * 0.6)
    sentence = max(text.rfind(mark, window_start, end) for mark in (". ", "! ", "? ", "… "))
    best = max(
        text.rfind("\n", window_start, end),
        sentence + 1 if sentence != -1 else -1,
    )
    if best <= window_start:
        best = text.rfind(" ", window_start, end)
    return best if best > start else end


def _next_start(text: str, end: int, overlap: int) -> int:
    """Where the next passage starts: up to `overlap` characters back, at the beginning of a
    sentence or at least of a word, because passages are shown to the user as quotes."""
    if not overlap:
        return end
    window = text[end - overlap : end]
    match = SENTENCE_START.search(window) or WORD_START.search(window)
    return end - overlap + (match.end() if match else 0)


def chunk_text(text: str, size: int = 1000, overlap: int = 200) -> list[str]:
    """Split text into overlapping passages, preferring paragraph and sentence boundaries."""
    if size <= 0:
        raise ValueError("size must be positive")
    overlap = max(0, min(overlap, size // 2))
    text = normalize(text)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = _cut(text, start, size)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = _next_start(text, end, overlap)
    return chunks
