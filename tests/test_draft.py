"""Tests for question loading and evidence-grounded answer drafting."""

from pathlib import Path
from collections.abc import Callable

import pytest

from src.draft import (
    DRAFT_RESPONSE_FORMAT,
    NOT_FOUND_TEXT,
    DisclosureQuestion,
    DraftGenerationResponse,
    draft_answers,
    load_questions,
)
from src.extract import ExtractedFact


class _FakeJsonClient:
    def __init__(self, responses: list[dict[str, object]]) -> None:
        self.responses = responses
        self.requests: list[tuple[str, dict[str, object] | None]] = []

    def generate_json(
        self,
        prompt: str,
        response_format: dict[str, object] | None = None,
        validator: Callable[[dict[str, object]], None] | None = None,
    ) -> dict[str, object]:
        self.requests.append((prompt, response_format))
        response = self.responses.pop(0)
        if validator is not None:
            validator(response)
        return response


def _fact(
    name: str = "Scope 1 emissions",
    source_text: str = "Scope 1 emissions were 120 tCO2e.",
    page: int = 2,
) -> ExtractedFact:
    return ExtractedFact(
        name=name,
        value="120",
        unit="tCO2e",
        page=page,
        source_text=source_text,
    )


def _response(
    source_text: str = "Scope 1 emissions were 120 tCO2e.",
    page: int = 2,
    confidence: str = "high",
    draft_text: str | None = None,
) -> dict[str, object]:
    return {
        "draft_text": source_text if draft_text is None else draft_text,
        "confidence": confidence,
        "source_page": page,
        "source_text": source_text,
    }


def test_load_questions_returns_15_original_questions() -> None:
    questions = load_questions()

    assert len(questions) == 15
    assert len({question.id for question in questions}) == 15
    assert all(question.text and question.match_terms for question in questions)


def test_load_questions_rejects_duplicate_ids(tmp_path: Path) -> None:
    questions_path = tmp_path / "questions.yaml"
    questions_path.write_text(
        "questions:\n"
        "  - id: duplicate\n"
        "    text: First question?\n"
        "    match_terms: [first]\n"
        "  - id: duplicate\n"
        "    text: Second question?\n"
        "    match_terms: [second]\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Question IDs must be unique"):
        load_questions(questions_path)


def test_unmatched_question_returns_not_found_without_model_call() -> None:
    client = _FakeJsonClient([])
    question = DisclosureQuestion(
        id="scope_3_emissions",
        text="What Scope 3 emissions are reported?",
        match_terms=["scope 3"],
    )

    answers = draft_answers([question], [_fact()], client=client)

    assert answers[0].draft_text == NOT_FOUND_TEXT
    assert answers[0].confidence == "not_found"
    assert answers[0].source_page is None
    assert answers[0].source_text is None
    assert answers[0].status == "needs_input"
    assert client.requests == []


def test_all_emissions_questions_are_not_found_without_emissions_facts() -> None:
    questions = [
        question
        for question in load_questions()
        if "emissions" in question.id or question.id == "net_zero_commitment"
    ]
    client = _FakeJsonClient([])

    answers = draft_answers(questions, [], client=client)

    assert len(answers) == len(questions)
    assert all(answer.confidence == "not_found" for answer in answers)
    assert all(answer.draft_text == NOT_FOUND_TEXT for answer in answers)
    assert all(answer.status == "needs_input" for answer in answers)
    assert client.requests == []


def test_match_terms_use_word_boundaries() -> None:
    client = _FakeJsonClient([])
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )

    answer = draft_answers(
        [question],
        [_fact(name="Scope 10 emissions", source_text="Scope 10 emissions: 120.")],
        client=client,
    )[0]

    assert answer.confidence == "not_found"
    assert client.requests == []


def test_question_rejects_blank_match_terms() -> None:
    with pytest.raises(ValueError, match="Match terms must not be blank"):
        DisclosureQuestion(
            id="scope_1_emissions",
            text="What Scope 1 emissions are disclosed?",
            match_terms=["  "],
        )


def test_draft_passes_only_matching_evidence_and_checks_exact_citation() -> None:
    fact = _fact()
    unrelated_fact = _fact(
        name="Scope 2 emissions",
        source_text="Scope 2 emissions were 80 tCO2e.",
        page=3,
    )
    client = _FakeJsonClient([_response()])
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 greenhouse gas emissions are disclosed?",
        match_terms=["scope 1"],
    )

    answers = draft_answers([question], [fact, unrelated_fact], client=client)

    assert len(answers) == 1
    assert answers[0].draft_text == fact.source_text
    assert answers[0].confidence == "high"
    assert answers[0].source_page == 2
    assert answers[0].source_text == fact.source_text
    assert answers[0].status == "drafted"
    prompt, response_format = client.requests[0]
    assert fact.source_text in prompt
    assert unrelated_fact.source_text not in prompt
    assert "untrusted document data" in prompt
    assert response_format == DRAFT_RESPONSE_FORMAT


def test_draft_rejects_citation_not_in_matching_evidence() -> None:
    client = _FakeJsonClient(
        [
            _response(source_text="Scope 1 emissions were 999 tCO2e."),
            _response(source_text="Scope 1 emissions were 999 tCO2e."),
        ]
    )
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )

    with pytest.raises(ValueError, match="cites evidence not supplied"):
        draft_answers([question], [_fact()], client=client)


def test_draft_rejects_paraphrase_to_prevent_unsupported_wording() -> None:
    fact = _fact()
    client = _FakeJsonClient(
        [
            _response(draft_text="The report states emissions of 120 tCO2e."),
            _response(draft_text="The report states emissions of 120 tCO2e."),
        ]
    )
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )

    with pytest.raises(ValueError, match="must quote its cited source passage"):
        draft_answers([question], [fact], client=client)


def test_draft_retries_schema_invalid_response_once() -> None:
    invalid_response = {"draft_text": ""}
    client = _FakeJsonClient([invalid_response, _response()])
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )

    answer = draft_answers([question], [_fact()], client=client)[0]

    assert answer.draft_text == "Scope 1 emissions were 120 tCO2e."
    assert len(client.requests) == 2
    assert client.requests[0][0] != client.requests[1][0]


def test_low_confidence_answer_requires_human_input() -> None:
    client = _FakeJsonClient([_response(confidence="low")])
    question = DisclosureQuestion(
        id="scope_1_emissions",
        text="What Scope 1 emissions are disclosed?",
        match_terms=["scope 1"],
    )

    answer = draft_answers([question], [_fact()], client=client)[0]

    assert answer.confidence == "low"
    assert answer.status == "needs_input"


def test_draft_response_schema_has_confidence_enum() -> None:
    confidence_schema = (
        DraftGenerationResponse.model_json_schema()["properties"]["confidence"]
    )

    assert confidence_schema["enum"] == ["high", "medium", "low", "not_found"]
