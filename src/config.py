"""Load local application settings and Gemini model configuration."""

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GEMINI_MODEL = "gemini-3.5-flash-lite"
CACHE_DIR = PROJECT_ROOT / ".cache" / "gemini"
DEFAULT_DATABASE_URL = "sqlite:///./data/disclosure_assistant.db"
DatabaseBackend = Literal["sqlite", "supabase"]

load_dotenv(PROJECT_ROOT / ".env")


def get_gemini_api_key() -> str:
    """Return the configured Gemini API key or explain how to provide it."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Copy .env.example to .env and add "
            "an AI Studio key before making a Gemini request."
        )
    return api_key


def get_database_backend() -> DatabaseBackend:
    """Return the configured local SQLite or Supabase PostgreSQL backend."""
    backend = os.getenv("DATABASE_BACKEND", "sqlite").strip().casefold()
    if backend == "sqlite":
        return "sqlite"
    if backend == "supabase":
        return "supabase"
    raise ValueError("DATABASE_BACKEND must be 'sqlite' or 'supabase'.")


def get_supabase_database_url() -> str:
    """Return the Supabase Postgres connection string without exposing it."""
    database_url = os.getenv("SUPABASE_DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError(
            "SUPABASE_DATABASE_URL is missing. Add the connection string "
            "from your Supabase project's Connect dialog to .env."
        )
    return database_url


def get_database_url() -> str:
    """Return the configured database URL or the local SQLite default."""
    return os.getenv("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL
