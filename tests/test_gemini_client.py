"""Tests for Gemini JSON generation, caching, and rate-limit retries."""

from pathlib import Path
from dataclasses import dataclass

import pytest
from google.genai.errors import APIError

from src import gemini_client
from src.gemini_client import GeminiJsonClient


@dataclass
class _FakeResponse:
    output_text: str | None


class _FakeInteractions:
    def __init__(self, responses: list[_FakeResponse | Exception]) -> None:
        self.responses = responses
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> _FakeResponse:
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class _FakeClient:
    def __init__(self, responses: list[_FakeResponse | Exception]) -> None:
        self.interactions = _FakeInteractions(responses)


def _rate_limit_error() -> APIError:
    return APIError(
        429,
        {
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "message": "Too many requests",
            }
        },
    )


def test_generate_json_uses_disk_cache_on_second_call(tmp_path: Path) -> None:
    sdk_client = _FakeClient([_FakeResponse(output_text='{"facts": []}')])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    first = client.generate_json("Extract facts from page 1.")
    second = client.generate_json("Extract facts from page 1.")

    assert first == second == {"facts": []}
    assert len(sdk_client.interactions.calls) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_generate_json_retries_429_with_exponential_backoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk_client = _FakeClient(
        [
            _rate_limit_error(),
            _rate_limit_error(),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    assert client.generate_json("Extract facts.") == {"facts": []}
    assert delays == [1.0, 2.0]
    assert len(sdk_client.interactions.calls) == 3


def test_generate_json_does_not_retry_non_429_api_errors(tmp_path: Path) -> None:
    sdk_client = _FakeClient([APIError(403, {"error": {"message": "Forbidden"}})])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with pytest.raises(APIError) as error:
        client.generate_json("Extract facts.")

    assert error.value.code == 403
    assert len(sdk_client.interactions.calls) == 1


def test_generate_json_caches_invalid_response_without_repeating_request(
    tmp_path: Path,
) -> None:
    sdk_client = _FakeClient([_FakeResponse(output_text="not JSON")])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with pytest.raises(ValueError, match="invalid JSON"):
        client.generate_json("Extract facts.")
    with pytest.raises(ValueError, match="invalid JSON"):
        client.generate_json("Extract facts.")

    assert len(sdk_client.interactions.calls) == 1
