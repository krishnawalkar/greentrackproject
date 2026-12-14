"""Tests for local Gemini configuration."""

import pytest

from src.config import get_gemini_api_key


def test_get_gemini_api_key_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    assert get_gemini_api_key() == "test-key"


def test_get_gemini_api_key_rejects_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is missing"):
        get_gemini_api_key()
