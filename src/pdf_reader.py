"""Extract selectable text from PDF pages while preserving page numbers."""

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(frozen=True)
class PageText:
    """Text extracted from a one-indexed PDF page."""

    page_number: int
    text: str


def read_pdf_pages(pdf_path: str | Path) -> list[PageText]:
    """Return page-tagged text for a PDF, retaining blank pages."""
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file does not exist: {path}")

    reader = PdfReader(path)
    pages: list[PageText] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append(PageText(page_number=page_number, text=text.strip()))
    return pages
