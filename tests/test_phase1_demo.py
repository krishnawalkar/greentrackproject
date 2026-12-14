"""Tests for the one-page Phase 1 command-line demo."""

import json
import sys
from pathlib import Path

import pytest

from scripts import phase1_demo
from src.pdf_reader import PageText


def test_demo_prints_json_for_selected_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    prompt_values: list[str] = []

    class _FakeGeminiClient:
        def generate_json(self, prompt: str) -> dict[str, object]:
            prompt_values.append(prompt)
            return {"facts": []}

    monkeypatch.setattr(
        phase1_demo,
        "read_pdf_pages",
        lambda _path: [PageText(1, "First page."), PageText(2, "Second page.")],
    )
    monkeypatch.setattr(phase1_demo, "GeminiJsonClient", _FakeGeminiClient)
    monkeypatch.setattr(
        sys,
        "argv",
        ["phase1_demo", str(tmp_path / "report.pdf"), "--page", "2"],
    )

    phase1_demo.main()

    assert json.loads(capsys.readouterr().out) == {"facts": []}
    assert "The source page number is 2" in prompt_values[0]
    assert "Second page." in prompt_values[0]
    assert "First page." not in prompt_values[0]
