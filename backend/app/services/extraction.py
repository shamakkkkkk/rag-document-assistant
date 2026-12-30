"""Reads the text out of PDF and TXT files."""

import codecs
import io
import logging
import re
import unicodedata
from collections import Counter

from pypdf import PdfReader

log = logging.getLogger(__name__)

NO_TEXT = "No text found in this file. Scanned pages are images: run text recognition (OCR) on them first."
LIST_ITEM = re.compile(r"(?:[-–—•●○■□▪◦‣·*]|\(?\d{1,3}[.)]|\(?[a-z][.)])\s", re.IGNORECASE)
# The two halves of a word at a line end: ("informa", "tion"), but also ("self", "certify").
HALVES = re.compile(r"\b(\w+)-[ \t]*\n[ \t]*([^\W\d_]+)")
LIGATURE = re.compile("[\ufb00-\ufb06]")
SYMBOL_FONT = re.compile("[\ue000-\uf8ff]+")
DOT_LEADER = re.compile(r"(?:\.[ \t]?){5,}")


class ExtractionError(Exception):
    """The file can't be read. The message is written for the user."""


def extract_pages(filename: str, data: bytes) -> list[tuple[int | None, str]]:
    """Return [(page number, text)]. Text files have no pages, so their page number is None."""
    name = filename.lower()
    if name.endswith(".txt"):
        pages: list[tuple[int | None, str]] = [(None, _join_fixed_width(decode_text(data)))]
    elif name.endswith(".pdf"):
        pages = _read_pdf(data)
    else:
        raise ExtractionError("Unsupported file type. Upload a .pdf or .txt file.")
    if not any(text.strip() for _, text in pages):
        raise ExtractionError(NO_TEXT)
    return pages


# --------------------------------------------------------------------------- PDF


def _read_pdf(data: bytes) -> list[tuple[int | None, str]]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("This PDF is protected with a password. Remove the password and try again.")
        page_count = len(reader.pages)
    except ExtractionError:
        raise
    except Exception as exc:
        log.warning("unreadable PDF: %s", exc)
        raise ExtractionError("This PDF is damaged or isn't a real PDF file.") from exc

    raw: list[str] = []
    for index in range(page_count):
        try:
            raw.append(clean(reader.pages[index].extract_text() or ""))
        except Exception as exc:  # one broken page must not cost the user the whole document
            log.warning("skipped page %d: %s", index + 1, exc)
            raw.append("")
    words = known_words(raw)
    return [(number, join_wrapped_lines(text, words)) for number, text in enumerate(raw, start=1)]


# --------------------------------------------------------------------------- line breaks


def join_wrapped_lines(text: str, words: set[str] | frozenset[str] = frozenset(), width: int = 0) -> str:
    """Undo the line breaks of the page layout.

    A line that fills the page width and doesn't end a sentence continues on the next line, so the
    two are joined. Short lines (headings, table rows) and list items stay on their own.
    words: "informa-" + "tion" becomes "information" only if that is one of the known words of the
    document. Otherwise the hyphen stays ("self-certify").
    width: length of a full line, by default that of the longest one.
    """
    lines = [line.strip() for line in text.splitlines()]
    full = 0.75 * (width or max((len(line) for line in lines), default=0))
    paragraphs: list[list[str]] = []  # the pieces of each one, joined at the end
    previous = ""
    for line in lines:
        ends_sentence = previous.endswith((".", "!", "?", ":", ";")) and not line[:1].islower()
        if line and len(previous) >= full and not ends_sentence and not LIST_ITEM.match(line) and paragraphs:
            pieces = paragraphs[-1]
            if previous.endswith("-") and line[:1].islower():
                left = re.search(r"\w*$", previous[-60:-1]).group()
                right = re.match(r"\w*", line).group()
                if left + right in words:
                    pieces[-1] = pieces[-1][:-1]
            else:
                pieces.append(" ")
            pieces.append(line)
        else:
            paragraphs.append([line])
        previous = line
    return "\n".join("".join(pieces) for pieces in paragraphs)


def known_words(pages: list[str]) -> set[str]:
    """The words of a document, as evidence for join_wrapped_lines().

    If most halves at its line ends make a word that also occurs in one piece, the document uses
    hyphenation. A first half that occurs nowhere else ("surpris-") then isn't a word of its own,
    so the complete word is taken as known, too."""
    count = Counter(word for text in pages for word in re.findall(r"\w+", text))
    halves = [pair for text in pages for pair in HALVES.findall(text) if pair[1][0].islower()]
    if 2 * sum(left + right in count for left, right in halves) <= len(halves):
        return set(count)
    at_line_end = Counter(left for left, _ in halves)
    return set(count) | {left + right for left, right in halves if count[left] == at_line_end[left]}


def _join_fixed_width(text: str) -> str:
    """Old e-mails and e-books are cut into lines of 60 to 80 characters. They are recognized by the
    many lines that begin in the middle of a sentence. In other text files a line is a paragraph."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if 3 * sum(line[0].islower() for line in lines) <= len(lines):
        return text
    width = sorted(map(len, lines))[len(lines) * 95 // 100]  # a few long addresses don't count
    return join_wrapped_lines(text, known_words([text]), width) if 50 <= width <= 120 else text


# --------------------------------------------------------------------------- characters


def decode_text(data: bytes) -> str:
    """Decode a .txt file: Unicode if possible, otherwise the two usual Windows encodings."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return clean(data.decode("utf-16", errors="replace"))
    if b"\x00" in data[:1000]:  # UTF-16 without a byte order mark: every ASCII character has a zero byte
        little_endian = data[1:1000:2].count(0) >= data[0:1000:2].count(0)
        return clean(data.decode("utf-16-le" if little_endian else "utf-16-be", errors="replace"))
    try:
        return clean(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return clean(data.decode("cp1251" if _looks_cyrillic(data) else "cp1252", errors="replace"))


def _looks_cyrillic(data: bytes) -> bool:
    """Single-byte encodings can't be told apart by decoding: every byte is valid in both.
    In Cyrillic text whole words are bytes above 0xC0 (plus the two for "Ё" and "ё"); in western text
    such bytes are accented letters that stand alone inside a word ("café")."""
    runs = [len(run) for run in re.findall(rb"[\xa8\xb8\xc0-\xff]+", data)]
    return sum(run for run in runs if run >= 3) > sum(runs) / 2


def clean(text: str) -> str:
    """Remove what PostgreSQL can't store (NUL, broken surrogates) and what only makes sense in print."""
    text = text.replace("\x00", "").replace("\u00ad", "").replace("\r\n", "\n").replace("\r", "\n")
    text = LIGATURE.sub(lambda match: unicodedata.normalize("NFKC", match.group()), text)  # "ﬁ" is one character
    text = SYMBOL_FONT.sub("•", text)  # bullets and icons whose meaning depends on the font
    text = DOT_LEADER.sub("… ", text)  # "Introduction . . . . . . 5"
    return text.encode("utf-8", errors="ignore").decode("utf-8")
