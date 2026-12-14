"""Tests for PDF page text extraction."""

from pathlib import Path

import pytest

from src import pdf_reader


class _FakePage:
    def __init__(self, text: str | None) -> None:
        self._text = text

    def extract_text(self) -> str | None:
        return self._text


class _FakeReader:
    def __init__(self, _path: Path) -> None:
        self.pages = [_FakePage(" First page \n"), _FakePage(None), _FakePage("Third.")]


def test_read_pdf_pages_preserves_page_numbers_and_blank_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_path = tmp_path / "report.pdf"
    pdf_path.touch()
    monkeypatch.setattr(pdf_reader, "PdfReader", _FakeReader)

    pages = pdf_reader.read_pdf_pages(pdf_path)

    assert [(page.page_number, page.text) for page in pages] == [
        (1, "First page"),
        (2, ""),
        (3, "Third."),
    ]


def test_read_pdf_pages_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="PDF file does not exist"):
        pdf_reader.read_pdf_pages(tmp_path / "missing.pdf")
