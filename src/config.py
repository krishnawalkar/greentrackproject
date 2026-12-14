"""Load local application settings and Gemini model configuration."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
GEMINI_MODEL = "gemini-3.8-flash"
CACHE_DIR = PROJECT_ROOT / ".cache" / "gemini"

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
