import pytest

from app.services.extraction import ExtractionError, extract_pages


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


def test_txt_utf8():
    assert extract_pages("a.txt", "Привет, мир".encode()) == [(None, "Привет, мир")]


def test_pdf_text_and_page_numbers():
    pages = extract_pages("doc.pdf", make_pdf("Hello RAG world"))
    assert pages[0][0] == 1
    assert "Hello RAG world" in pages[0][1]


def test_corrupt_pdf_raises_friendly_error():
    with pytest.raises(ExtractionError):
        extract_pages("bad.pdf", b"not a pdf at all")


def test_unsupported_extension():
    with pytest.raises(ExtractionError):
        extract_pages("a.docx", b"x")
