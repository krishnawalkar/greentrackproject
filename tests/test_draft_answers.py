"""Tests for the saved-document answer drafting command."""

import json
import sys

import pytest

from scripts import draft_answers as draft_answers_script
from src.draft import DraftedAnswer, DisclosureQuestion
from src.extract import ExtractedFact


class _FakeEngine:
    disposed = False

    def dispose(self) -> None:
        self.disposed = True


def test_runner_loads_facts_drafts_answers_and_prints_summary(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    engine = _FakeEngine()
    fake_fact = ExtractedFact(
        name="Scope 1 emissions",
        value="120",
        unit="tCO2e",
        page=2,
        source_text="Scope 1 emissions were 120 tCO2e.",
    )
    fake_question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )
    fake_answer = DraftedAnswer(
        question_id=fake_question.id,
        draft_text="Not found in document",
        confidence="not_found",
        source_page=None,
        source_text=None,
        status="needs_input",
    )
    saved: dict[str, object] = {}

    monkeypatch.setattr(draft_answers_script, "create_database", lambda: engine)
    monkeypatch.setattr(
        draft_answers_script,
        "load_document_facts",
        lambda _engine, document_id: [fake_fact]
        if document_id == "document-id"
        else [],
    )
    monkeypatch.setattr(
        draft_answers_script, "load_questions", lambda: [fake_question]
    )
    monkeypatch.setattr(
        draft_answers_script, "draft_answers", lambda questions, facts: [fake_answer]
    )
    monkeypatch.setattr(
        draft_answers_script,
        "save_answers",
        lambda _engine, document_id, answers: saved.update(
            document_id=document_id, answers=answers
        ),
    )
    monkeypatch.setattr(
        sys, "argv", ["draft_answers", "document-id"]
    )

    draft_answers_script.main()

    assert json.loads(capsys.readouterr().out) == {
        "document_id": "document-id",
        "answers_saved": 1,
        "statuses": {"needs_input": 1},
    }
    assert saved["document_id"] == "document-id"
    assert saved["answers"] == [fake_answer]
    assert engine.disposed
