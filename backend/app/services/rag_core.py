"""Pure RAG logic (no database, no network) so it can be unit-tested."""
import re
from dataclasses import dataclass
from typing import Callable

NOT_FOUND_TEXT = (
    "I couldn't find the answer to this in your uploaded documents. "
    "Try rephrasing the question with more detail."
)

SYSTEM_PROMPT = (
    "You answer questions using ONLY the numbered context passages provided by the user.\n"
    "Rules:\n"
    "- If the passages do not contain the answer, reply with exactly: NOT_FOUND\n"
    "- Never use outside knowledge and never guess.\n"
    "- Write the answer as normal sentences. After a statement, add the number of the passage it "
    "came from in square brackets, e.g. [1]. Never reply with only passage numbers.\n"
    "- If the question is just a keyword or topic, briefly summarize what the passages say about it.\n"
    "- Words like he, his, she, her, this person, the author refer to the person or subject the "
    "passages are about.\n"
    "- Be concise and answer in the language of the question."
)
RETRY_NOTE = "\n\nWrite the answer as plain sentences. Do not answer with passage numbers only."
MAX_FALLBACK_SOURCES = 3

CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    filename: str
    page: int | None
    content: str
    similarity: float


def build_user_prompt(question: str, hits: list[Hit]) -> str:
    parts = ["Context passages:\n"]
    for number, hit in enumerate(hits, start=1):
        where = f"file: {hit.filename}" + (f", page {hit.page}" if hit.page else "")
        parts.append(f"[{number}] ({where})\n{hit.content}\n")
    parts.append(f"Question: {question}")
    return "\n".join(parts)


def is_not_found(raw: str) -> bool:
    cleaned = raw.strip().strip("`*_.! \n\t").upper()
    return cleaned == "NOT_FOUND" or cleaned.startswith("NOT_FOUND")


def cited_numbers(text: str) -> set[int]:
    numbers: set[int] = set()
    for group in CITATION_RE.findall(text):
        numbers.update(int(n) for n in re.findall(r"\d+", group))
    return numbers


def strip_citations(text: str) -> str:
    """Remove [n] markers: they are used internally to pick sources, not shown to the user."""
    text = CITATION_RE.sub("", text)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def has_content(text: str) -> bool:
    return len(re.findall(r"\w", text)) >= 2


def _not_found() -> dict:
    return {"status": "not_found", "answer": NOT_FOUND_TEXT, "sources": []}


def answer_from_hits(
    question: str,
    hits: list[Hit],
    min_similarity: float,
    chat_fn: Callable[[str, str], str],
) -> dict:
    """hits must be sorted by similarity (best first). chat_fn(system, user) -> text."""
    relevant = [h for h in hits if h.similarity >= min_similarity]
    if not relevant:
        return _not_found()

    prompt = build_user_prompt(question, relevant)
    for attempt in (prompt, prompt + RETRY_NOTE):
        raw = chat_fn(SYSTEM_PROMPT, attempt)
        if is_not_found(raw):
            return _not_found()
        text = strip_citations(raw)
        if has_content(text):
            break
    else:  # the model only produced citation numbers twice
        return _not_found()

    cited = cited_numbers(raw) & set(range(1, len(relevant) + 1))
    chosen = [h for number, h in enumerate(relevant, start=1) if number in cited]
    if not chosen:
        chosen = relevant[:MAX_FALLBACK_SOURCES]
    return {
        "status": "answered",
        "answer": text,
        "sources": [
            {"document_id": h.document_id, "filename": h.filename, "page": h.page, "text": h.content}
            for h in chosen
        ],
    }
