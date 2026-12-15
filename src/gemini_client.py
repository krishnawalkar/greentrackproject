"""Call Gemini for JSON output with rate-limit retries and a disk response cache."""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from google import genai
from google.genai import types
from google.genai.errors import APIError
from google.genai._interactions_errors import (
    APIConnectionError as GeminiConnectionError,
    APITimeoutError as GeminiTimeoutError,
    APIStatusError as GeminiStatusError,
)
from httpx2 import TimeoutException

from src.config import (
    CACHE_DIR,
    GEMINI_MODEL,
    get_gemini_api_key,
)

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
INITIAL_RETRY_DELAY_SECONDS = 1.0
REQUEST_TIMEOUT_SECONDS = 90
REQUEST_TIMEOUT_MILLISECONDS = 90_000
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504, 529}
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
            sdk_client if sdk_client is not None else _create_sdk_client()
        )
        self._cache_dir = cache_dir

    def generate_json(
        self,
        prompt: str,
        response_format: dict[str, object] | None = None,
        validator: Callable[[dict[str, object]], None] | None = None,
    ) -> dict[str, object]:
        """Return valid JSON, refreshing cache entries rejected by the caller."""
        requested_format = RESPONSE_FORMAT if response_format is None else response_format
        cache_path = self._cache_path(prompt, requested_format)
        if cache_path.exists():
            logger.info("Gemini cache hit.")
            try:
                cached_json = self._parse_json_object(
                    self._read_cached_response(cache_path)
                )
                self._validate_response(cached_json, validator)
            except ValueError as error:
                logger.warning(
                    "Cached Gemini response failed validation (%s); requesting a fresh response.",
                    error,
                )
            else:
                return cached_json

        logger.info("Gemini cache miss; sending request to %s.", GEMINI_MODEL)
        raw_response = self._request_with_retry(prompt, requested_format)
        parsed_response = self._parse_json_object(raw_response)
        self._validate_response(parsed_response, validator)
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps({"response": raw_response}, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info("Validated Gemini response saved to local cache.")
        return parsed_response

    def _cache_path(
        self, prompt: str, response_format: dict[str, object]
    ) -> Path:
        cache_input = json.dumps(
            {
                "model": GEMINI_MODEL,
                "prompt": prompt,
                "response_format": response_format,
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

    @staticmethod
    def _validate_response(
        response: dict[str, object],
        validator: Callable[[dict[str, object]], None] | None,
    ) -> None:
        if validator is not None:
            validator(response)

    def _request_with_retry(
        self, prompt: str, response_format: dict[str, object]
    ) -> str:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            logger.info(
                "Gemini request attempt %d/%d (timeout: %d seconds).",
                attempt,
                MAX_ATTEMPTS,
                REQUEST_TIMEOUT_SECONDS,
            )
            try:
                response = self._client.interactions.create(
                    model=GEMINI_MODEL,
                    input=prompt,
                    response_format=response_format,
                    timeout=REQUEST_TIMEOUT_SECONDS,
                    automatic_continuation=False,
                )
            except (APIError, GeminiStatusError) as error:
                status_code, status, message = _api_error_details(error)
                retryable = _is_retryable_api_error(error)
                if not retryable or attempt == MAX_ATTEMPTS:
                    logger.error(
                        "Gemini API request failed (HTTP %s, status %s): %s%s",
                        status_code,
                        status,
                        message,
                        " No retries remain." if retryable else " This error is not retryable.",
                    )
                    raise
                delay = INITIAL_RETRY_DELAY_SECONDS * (2 ** (attempt - 1))
                logger.warning(
                    "Gemini API request failed (HTTP %s, status %s): %s "
                    "Retrying in %.0f seconds.",
                    status_code,
                    status,
                    message,
                    delay,
                )
                time.sleep(delay)
            except (GeminiConnectionError, TimeoutException, TimeoutError) as error:
                is_timeout = isinstance(error, (GeminiTimeoutError, TimeoutException, TimeoutError))
                error_kind = "timed out" if is_timeout else "connection failed"
                if attempt == MAX_ATTEMPTS:
                    logger.error(
                        "Gemini request %s after %d attempts: %s",
                        error_kind,
                        MAX_ATTEMPTS,
                        error,
                    )
                    raise
                delay = INITIAL_RETRY_DELAY_SECONDS * (2 ** (attempt - 1))
                logger.warning(
                    "Gemini request %s: %s Retrying in %.0f seconds.",
                    error_kind,
                    error,
                    delay,
                )
                time.sleep(delay)
            else:
                if response.output_text is None:
                    raise ValueError("Gemini returned no text to parse as JSON.")
                logger.info("Gemini request succeeded.")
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


def _api_error_details(
    error: APIError | GeminiStatusError,
) -> tuple[int, str, str]:
    if isinstance(error, APIError):
        return (
            error.code,
            error.status or "unknown",
            error.message or "No error message provided.",
        )
    return (
        error.status_code,
        str(error.status_code),
        error.message or "No error message provided.",
    )


def _create_sdk_client() -> _GenAIClient:
    http_options = types.HttpOptions(
        timeout=REQUEST_TIMEOUT_MILLISECONDS,
        retry_options=types.HttpRetryOptions(attempts=1),
    )
    return genai.Client(
        api_key=get_gemini_api_key(),
        http_options=http_options,
    )


def _is_retryable_api_error(error: APIError | GeminiStatusError) -> bool:
    status_code, _status, message = _api_error_details(error)
    if status_code in RETRYABLE_STATUS_CODES:
        return True
    return status_code == 404 and "gateway not found" in message.casefold()
