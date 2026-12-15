"""Tests for the extraction-to-database command-line runner."""

import json
import sys
from pathlib import Path

import pytest

from scripts import extract_report
from src.extract import ExtractedFact
from src.pdf_reader import PageText


class _FakeEngine:
    disposed = False

    def dispose(self) -> None:
        self.disposed = True


def test_runner_saves_selected_page_and_prints_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf_path = tmp_path / "report.pdf"
    saved: dict[str, object] = {}
    engine = _FakeEngine()

    monkeypatch.setattr(
        extract_report,
        "read_pdf_pages",
        lambda _path: [PageText(1, "First page."), PageText(2, "Second page.")],
    )
    monkeypatch.setattr(
        extract_report,
        "extract_facts",
        lambda pages: [
            ExtractedFact(
                name="Reporting year",
                value="2025",
                unit="",
                page=pages[0].page_number,
                source_text="Second page.",
            )
        ],
    )
    monkeypatch.setattr(extract_report, "create_database", lambda: engine)

    def save_facts(
        passed_engine: _FakeEngine,
        filename: str,
        page_count: int,
        facts: list[ExtractedFact],
    ) -> str:
        saved.update(
            engine=passed_engine,
            filename=filename,
            page_count=page_count,
            facts=facts,
        )
        return "document-id"

    monkeypatch.setattr(extract_report, "save_document_facts", save_facts)
    monkeypatch.setattr(
        sys, "argv", ["extract_report", str(pdf_path), "--page", "2"]
    )

    extract_report.main()

    assert json.loads(capsys.readouterr().out) == {
        "document_id": "document-id",
        "filename": "report.pdf",
        "page_count": 2,
        "facts_saved": 1,
    }
    assert saved["page_count"] == 2
    assert saved["facts"][0].page == 2
    assert engine.disposed
