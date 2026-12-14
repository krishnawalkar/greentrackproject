"""Call Gemini for JSON output with rate-limit retries and a disk response cache."""

import hashlib
import json
import time
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai.errors import APIError

from src.config import CACHE_DIR, GEMINI_MODEL, get_gemini_api_key

MAX_ATTEMPTS = 3
INITIAL_RETRY_DELAY_SECONDS = 1.0
RESPONSE_FORMAT = {
    "type": "text",
    "mime_type": "application/json",
    "schema": {
        "type": "object",
        "properties": {
            "facts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "value": {"type": "string"},
                        "unit": {"type": "string"},
                        "page": {"type": "integer"},
                        "source_text": {"type": "string"},
                    },
                    "required": ["name", "value", "unit", "page", "source_text"],
                },
            }
        },
        "required": ["facts"],
    },
}


class _InteractionResponse(Protocol):
    output_text: str | None


class _Interactions(Protocol):
    def create(self, **kwargs: object) -> _InteractionResponse: ...


class _GenAIClient(Protocol):
    interactions: _Interactions


class GeminiJsonClient:
    """Generate JSON responses using Gemini and cache each successful API response."""

    def __init__(
        self,
        *,
        sdk_client: _GenAIClient | None = None,
        cache_dir: Path = CACHE_DIR,
    ) -> None:
        self._client = (
            sdk_client
            if sdk_client is not None
            else genai.Client(api_key=get_gemini_api_key())
        )
        self._cache_dir = cache_dir

    def generate_json(self, prompt: str) -> dict[str, object]:
        """Return a JSON object, retrying API 429 errors and caching raw responses."""
        cache_path = self._cache_path(prompt)
        if cache_path.exists():
            raw_response = self._read_cached_response(cache_path)
        else:
            raw_response = self._request_with_retry(prompt)
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"response": raw_response}, ensure_ascii=False),
                encoding="utf-8",
            )
        return self._parse_json_object(raw_response)

    def _cache_path(self, prompt: str) -> Path:
        cache_input = json.dumps(
            {
                "model": GEMINI_MODEL,
                "prompt": prompt,
                "response_format": RESPONSE_FORMAT,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(cache_input.encode("utf-8")).hexdigest()
        return self._cache_dir / f"{digest}.json"

    def _read_cached_response(self, cache_path: Path) -> str:
        cached_data = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(cached_data, dict) or not isinstance(
            cached_data.get("response"), str
        ):
            raise ValueError(f"Gemini cache entry is invalid: {cache_path}")
        return cached_data["response"]

    def _request_with_retry(self, prompt: str) -> str:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self._client.interactions.create(
                    model=GEMINI_MODEL,
                    input=prompt,
                    response_format=RESPONSE_FORMAT,
                )
            except APIError as error:
                if error.code != 429 or attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(INITIAL_RETRY_DELAY_SECONDS * (2 ** (attempt - 1)))
            else:
                if response.output_text is None:
                    raise ValueError("Gemini returned no text to parse as JSON.")
                return response.output_text

        raise RuntimeError("Gemini retry loop ended without a response.")

    @staticmethod
    def _parse_json_object(raw_response: str) -> dict[str, object]:
        try:
            parsed_response = json.loads(raw_response)
        except json.JSONDecodeError as error:
            raise ValueError("Gemini returned invalid JSON.") from error
        if not isinstance(parsed_response, dict):
            raise ValueError("Gemini response must be a JSON object.")
        return parsed_response
