"""Tests for local Gemini configuration."""

import pytest

from src.config import (
    DEFAULT_DATABASE_URL,
    get_database_backend,
    get_database_url,
    get_gemini_api_key,
    get_supabase_database_url,
)


def test_get_gemini_api_key_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    assert get_gemini_api_key() == "test-key"


def test_get_gemini_api_key_rejects_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is missing"):
        get_gemini_api_key()


def test_get_database_backend_defaults_to_sqlite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_BACKEND", raising=False)

    assert get_database_backend() == "sqlite"


def test_get_database_backend_accepts_supabase(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_BACKEND", "supabase")

    assert get_database_backend() == "supabase"


def test_get_database_backend_rejects_unknown_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_BACKEND", "remote-db")

    with pytest.raises(ValueError, match="sqlite.*supabase"):
        get_database_backend()


def test_get_supabase_database_url_requires_connection_string(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("SUPABASE_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="SUPABASE_DATABASE_URL is missing"):
        get_supabase_database_url()


def test_get_supabase_database_url_reads_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "SUPABASE_DATABASE_URL",
        "postgresql://user:password@db.example.supabase.co:5432/postgres",
    )

    assert get_supabase_database_url().startswith("postgresql://user:")


def test_get_database_url_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./custom.db")

    assert get_database_url() == "sqlite:///./custom.db"


def test_get_database_url_defaults_to_local_sqlite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)

    assert get_database_url() == DEFAULT_DATABASE_URL
