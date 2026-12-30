import io
import textwrap

import pytest
from pypdf import PdfReader, PdfWriter

from app.services import extraction
from app.services.extraction import ExtractionError, decode_text, extract_pages, join_wrapped_lines, known_words


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


@pytest.mark.parametrize(
    "encoding, text",
    [
        ("utf-8", "Привет, café"),
        ("utf-8-sig", "Привет, café"),
        ("utf-16", "Привет, café"),
        ("utf-16-le", "Hello without a byte order mark"),
        ("utf-16-be", "Hello without a byte order mark"),
        # An even number of bytes used to be read as UTF-16 and turned into random symbols.
        ("cp1251", "Договор аренды: оплата до 5 числа."),
        ("cp1251", "Ёлка и ещё 3 шт."),
        # Western text used to be read as Cyrillic: "cafй".
        ("cp1252", "Le café est déjà fermé."),
        ("cp1252", "Größe: 12 m², Straße 5"),
    ],
)
def test_text_encodings(encoding, text):
    assert decode_text(text.encode(encoding)) == text


def test_characters_the_database_rejects_are_removed():
    assert extraction.clean("a\x00b\ud800c\u00add\r\ne") == "abcd\ne"


def test_print_typography_becomes_plain_text():
    assert extraction.clean("the \ufb01eld of\ufb01ce") == "the field office"  # LaTeX: "fi" is one character
    assert extraction.clean("\uf0a7\uf020First\n\uf0b7 Second") == "•First\n• Second"  # bullets of Word's symbol fonts
    assert extraction.clean("Introduction . . . . . . . 5\nMethods.......12") == "Introduction … 5\nMethods… 12"
    assert extraction.clean("12 m², ½ price, wait... what?") == "12 m², ½ price, wait... what?"


def test_txt_has_no_page_numbers():
    assert extract_pages("a.txt", "Привет, мир".encode()) == [(None, "Привет, мир")]


def test_pdf_text_and_page_numbers():
    pages = extract_pages("doc.pdf", make_pdf("Hello RAG world"))
    assert pages[0][0] == 1
    assert "Hello RAG world" in pages[0][1]


@pytest.mark.parametrize("name, data", [("bad.pdf", b"not a pdf at all"), ("a.docx", b"x"), ("blank.txt", b" \n ")])
def test_unreadable_files_raise_a_friendly_error(name, data):
    with pytest.raises(ExtractionError):
        extract_pages(name, data)


@pytest.mark.parametrize("algorithm", ["RC4-128", "AES-128", "AES-256"])
def test_encrypted_pdfs(algorithm):
    def encrypted(password: str) -> bytes:
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf("Hello RAG world"))))
        writer.encrypt(password, owner_password="owner", algorithm=algorithm)
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue()

    # Many forms and manuals are only protected against changes. They open without a password.
    assert "Hello RAG world" in extract_pages("form.pdf", encrypted(""))[0][1]
    with pytest.raises(ExtractionError, match="password"):
        extract_pages("locked.pdf", encrypted("secret"))


def test_one_broken_page_does_not_lose_the_document(monkeypatch):
    writer = PdfWriter()
    for text in ("first", "second"):
        writer.append(io.BytesIO(make_pdf(text)))
    buffer = io.BytesIO()
    writer.write(buffer)
    original = extraction.PdfReader

    class Reader(original):
        @property
        def pages(self):
            pages = list(super().pages)
            pages[0].extract_text = lambda: 1 / 0
            return pages

    monkeypatch.setattr(extraction, "PdfReader", Reader)
    pages = extract_pages("doc.pdf", buffer.getvalue())
    assert pages[0] == (1, "")
    assert "second" in pages[1][1]


def test_wrapped_lines_become_sentences_again():
    text = (
        "Working hours\n"
        "Core hours are 10:00 to 15:00, Monday to Thursday, when everyone should\n"
        "be reachable.\n"
        "Meals abroad £45 a day\n"
        "Hotel £140 a night, or £180 in London, and nothing at all in other cities\n"
        "• a list item after a full line"
    )
    assert join_wrapped_lines(text).split("\n") == [
        "Working hours",
        "Core hours are 10:00 to 15:00, Monday to Thursday, when everyone should be reachable.",
        "Meals abroad £45 a day",
        "Hotel £140 a night, or £180 in London, and nothing at all in other cities",
        "• a list item after a full line",
    ]


def test_hyphen_at_the_line_end():
    assert join_wrapped_lines("some informa-\ntion", {"information"}) == "some information"
    assert join_wrapped_lines("you can self-\ncertify", {"certify"}) == "you can self-certify"


def test_documents_with_hyphenation():
    first_page = "A surpris-\ning re-\nsult, and an impor-\ntant one for self-\nstudy: the ex-\nperiment"
    words = known_words([first_page, "important self experiment result"])
    assert "surprising" in words  # "surpris" isn't a word, and most other words here are broken as well
    assert "selfstudy" not in words
    assert "crossfunctional" not in known_words(["She led cross-\nfunctional teams."])


BOOK = (
    "She took down a jar from one of the shelves as she passed; it was labelled “ORANGE MARMALADE”, but to her great "
    "disappointment it was empty: she did not like to drop the jar for fear of killing somebody underneath, so managed "
    "to put it into one of the cupboards as she fell past it."
)


def test_books_and_emails_with_a_fixed_line_width():
    text = f"CHAPTER I.\nDown the Rabbit-Hole\n\n{textwrap.fill(BOOK, 72)}\n\n{textwrap.fill(BOOK, 72)}\n"
    joined = f"CHAPTER I.\nDown the Rabbit-Hole\n\n{BOOK}\n\n{BOOK}"
    assert extract_pages("alice.txt", text.encode()) == [(None, joined)]


@pytest.mark.parametrize(
    "text",
    [
        "\n".join(f"Item {n}: a line with a price of {n} euros and without a full stop" for n in range(10, 30)),
        "milk\nbread\nbutter\napples",
        f"{BOOK}\n{BOOK}",
    ],
)
def test_other_text_files_keep_their_lines(text):
    assert extract_pages("notes.txt", text.encode()) == [(None, text)]
