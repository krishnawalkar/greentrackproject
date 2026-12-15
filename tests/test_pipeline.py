"""Tests for processing and persisting a report through the pipeline."""

from pathlib import Path

import pytest

from src import pipeline
from src.draft import DraftedAnswer
from src.extract import ExtractedFact
from src.pdf_reader import PageText


class _FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    def dispose(self) -> None:
        self.disposed = True


def test_process_document_extracts_drafts_and_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = _FakeEngine()
    fact = ExtractedFact(
        name="Scope 1 emissions",
        value="120",
        unit="tCO2e",
        page=1,
        source_text="Scope 1 emissions were 120 tCO2e.",
    )
    answer = DraftedAnswer(
        question_id="scope_1_emissions",
        draft_text="120 tCO2e.",
        confidence="high",
        source_page=1,
        source_text=fact.source_text,
        status="drafted",
    )
    saved: dict[str, object] = {}
    monkeypatch.setattr(
        pipeline,
        "read_pdf_pages",
        lambda _path: [PageText(1, fact.source_text)],
    )
    monkeypatch.setattr(pipeline, "extract_facts", lambda pages: [fact])
    monkeypatch.setattr(pipeline, "load_questions", lambda: ["question"])
    monkeypatch.setattr(
        pipeline,
        "draft_answers",
        lambda questions, facts: [answer],
    )
    monkeypatch.setattr(pipeline, "create_database", lambda: engine)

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

    def save_drafts(
        passed_engine: _FakeEngine,
        document_id: str,
        answers: list[DraftedAnswer],
    ) -> None:
        saved.update(
            answers_engine=passed_engine,
            document_id=document_id,
            answers=answers,
        )

    monkeypatch.setattr(pipeline, "save_document_facts", save_facts)
    monkeypatch.setattr(pipeline, "save_answers", save_drafts)

    document_id = pipeline.process_document(tmp_path / "report.pdf", "report.pdf")

    assert document_id == "document-id"
    assert saved["filename"] == "report.pdf"
    assert saved["page_count"] == 1
    assert saved["facts"] == [fact]
    assert saved["answers"] == [answer]
    assert saved["document_id"] == document_id
    assert engine.disposed


def test_process_document_rejects_scanned_pdf_before_gemini_or_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        pipeline,
        "read_pdf_pages",
        lambda _path: [PageText(1, "")],
    )
    monkeypatch.setattr(
        pipeline,
        "extract_facts",
        lambda _pages: pytest.fail("No-text documents must not call Gemini."),
    )
    monkeypatch.setattr(
        pipeline,
        "create_database",
        lambda: pytest.fail("No-text documents must not create a database."),
    )

    with pytest.raises(ValueError, match="no selectable text"):
        pipeline.process_document(tmp_path / "scanned.pdf", "scanned.pdf")
