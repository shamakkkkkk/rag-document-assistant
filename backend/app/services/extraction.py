import io
from pypdf import PdfReader


class ExtractionError(Exception):
    pass


def extract_pages(filename: str, data: bytes) -> list[tuple[int | None, str]]:
    """Return [(page_number | None, text)]. Text-based PDFs and UTF-8/Latin-1 TXT only (no OCR)."""
    name = filename.lower()
    if name.endswith(".txt"):
        for encoding in ("utf-8-sig", "utf-16", "cp1251", "latin-1"):
            try:
                text = data.decode(encoding)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        else:  # pragma: no cover - latin-1 never fails
            raise ExtractionError("Could not decode the text file.")
        return [(None, text)]

    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                raise ExtractionError("The PDF is password-protected.")
            pages = []
            for number, page in enumerate(reader.pages, start=1):
                pages.append((number, page.extract_text() or ""))
        except ExtractionError:
            raise
        except Exception as exc:
            raise ExtractionError(f"Could not read the PDF: {exc}") from exc
        return pages

    raise ExtractionError("Unsupported file type. Upload a .pdf or .txt file.")
