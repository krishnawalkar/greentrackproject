"""Tests for schema-validated and evidence-grounded fact extraction."""

import logging
from typing import Any

from src.extract import ExtractedFact, extract_facts
from src.pdf_reader import PageText


class _FakeJsonClient:
    def __init__(self, responses: list[dict[str, Any] | Exception]) -> None:
        self.responses = responses
        self.prompts: list[str] = []

    def generate_json(self, prompt: str) -> dict[str, object]:
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _valid_response(page: int = 1) -> dict[str, object]:
    return {
        "facts": [
            {
                "name": "Scope 1 emissions",
                "value": "120",
                "unit": "tCO2e",
                "page": page,
                "source_text": "Scope 1 emissions were 120 tCO2e.",
            }
        ]
    }


def test_extract_facts_validates_page_and_source_passage() -> None:
    client = _FakeJsonClient([_valid_response()])

    facts = extract_facts(
        [PageText(1, "Scope 1 emissions were 120 tCO2e.")],
        client=client,
    )

    assert facts == [
        ExtractedFact(
            name="Scope 1 emissions",
            value="120",
            unit="tCO2e",
            page=1,
            source_text="Scope 1 emissions were 120 tCO2e.",
        )
    ]
    assert "untrusted document data" in client.prompts[0]


def test_extract_facts_retries_invalid_json_schema_once() -> None:
    invalid_response = {"facts": [{"name": "Scope 1 emissions"}]}
    client = _FakeJsonClient([invalid_response, _valid_response()])

    facts = extract_facts(
        [PageText(1, "Scope 1 emissions were 120 tCO2e.")],
        client=client,
    )

    assert len(facts) == 1
    assert len(client.prompts) == 2
    assert client.prompts[0] != client.prompts[1]


def test_extract_facts_skips_page_after_second_validation_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    invalid_response = {
        "facts": [
            {
                "name": "Scope 1 emissions",
                "value": "120",
                "unit": "tCO2e",
                "page": 2,
                "source_text": "Scope 1 emissions were 120 tCO2e.",
            }
        ]
    }
    client = _FakeJsonClient([invalid_response, invalid_response])

    with caplog.at_level(logging.ERROR, logger="src.extract"):
        facts = extract_facts(
            [PageText(1, "Scope 1 emissions were 120 tCO2e.")],
            client=client,
        )

    assert facts == []
    assert len(client.prompts) == 2
    assert "Skipping page 1" in caplog.text


def test_extract_facts_does_not_call_gemini_for_blank_pages() -> None:
    client = _FakeJsonClient([])

    assert extract_facts([PageText(1, "  \n ")], client=client) == []
    assert client.prompts == []
