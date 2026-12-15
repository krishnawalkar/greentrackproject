"""Tests for Gemini JSON generation, caching, and rate-limit retries."""

from pathlib import Path
from dataclasses import dataclass

import pytest
from google.genai import types
from google.genai.errors import APIError
from google.genai._interactions_errors import (
    APITimeoutError,
    APIStatusError,
)
from httpx2 import Request, Response
from httpx2 import TimeoutException

from src import gemini_client
from src.gemini_client import (
    GeminiJsonClient,
    REQUEST_TIMEOUT_MILLISECONDS,
    REQUEST_TIMEOUT_SECONDS,
)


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


def _api_error(code: int, message: str, status: str) -> APIError:
    return APIError(
        code,
        {"error": {"code": code, "status": status, "message": message}},
    )


def _interactions_api_error(code: int, message: str) -> APIStatusError:
    request = Request("POST", "https://generativelanguage.googleapis.com/v1/interactions")
    response = Response(code, request=request)
    return APIStatusError(message, response=response, body={"message": message})


def _interaction_timeout_error() -> APITimeoutError:
    request = Request("POST", "https://generativelanguage.googleapis.com/v1/interactions")
    return APITimeoutError(request)


def test_generate_json_uses_disk_cache_on_second_call(tmp_path: Path) -> None:
    sdk_client = _FakeClient([_FakeResponse(output_text='{"facts": []}')])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    first = client.generate_json("Extract facts from page 1.")
    second = client.generate_json("Extract facts from page 1.")

    assert first == second == {"facts": []}
    assert len(sdk_client.interactions.calls) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_generate_json_does_not_cache_invalid_json(tmp_path: Path) -> None:
    sdk_client = _FakeClient(
        [
            _FakeResponse(output_text="not JSON"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with pytest.raises(ValueError, match="invalid JSON"):
        client.generate_json("Extract facts.")
    assert list(tmp_path.glob("*.json")) == []

    assert client.generate_json("Extract facts.") == {"facts": []}
    assert len(sdk_client.interactions.calls) == 2
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_generate_json_refreshes_cache_rejected_by_schema_validator(
    tmp_path: Path,
) -> None:
    sdk_client = _FakeClient(
        [
            _FakeResponse(output_text='{"wrong": true}'),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)
    prompt = "Extract facts."

    client.generate_json(prompt)

    def require_facts(response: dict[str, object]) -> None:
        if "facts" not in response:
            raise ValueError("Missing facts array.")

    assert client.generate_json(prompt, validator=require_facts) == {"facts": []}
    assert len(sdk_client.interactions.calls) == 2
    assert "facts" in client.generate_json(prompt)
def test_generate_json_sets_request_timeout(tmp_path: Path) -> None:
    sdk_client = _FakeClient([_FakeResponse(output_text='{"facts": []}')])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    client.generate_json("Extract facts.")

    assert sdk_client.interactions.calls[0]["timeout"] == REQUEST_TIMEOUT_SECONDS
    assert sdk_client.interactions.calls[0]["automatic_continuation"] is False


def test_default_sdk_client_uses_http_timeout_without_internal_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    fake_client = _FakeClient([])

    def create_client(**kwargs: object) -> _FakeClient:
        captured.update(kwargs)
        return fake_client

    monkeypatch.setattr(gemini_client, "get_gemini_api_key", lambda: "test-key")
    monkeypatch.setattr(gemini_client.genai, "Client", create_client)
    GeminiJsonClient(cache_dir=tmp_path)

    http_options = captured["http_options"]
    assert isinstance(http_options, types.HttpOptions)
    assert http_options.timeout == REQUEST_TIMEOUT_MILLISECONDS
    assert http_options.retry_options is not None
    assert http_options.retry_options.attempts == 1


def test_generate_json_cache_key_includes_requested_schema(
    tmp_path: Path,
) -> None:
    sdk_client = _FakeClient(
        [
            _FakeResponse(output_text='{"first": true}'),
            _FakeResponse(output_text='{"second": true}'),
        ]
    )
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)
    first_format = {"type": "text", "schema": {"title": "first"}}
    second_format = {"type": "text", "schema": {"title": "second"}}

    assert client.generate_json("same prompt", first_format) == {"first": True}
    assert client.generate_json("same prompt", second_format) == {"second": True}

    assert len(sdk_client.interactions.calls) == 2
    assert len(list(tmp_path.glob("*.json"))) == 2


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


def test_generate_json_retries_gateway_not_found_with_terminal_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sdk_client = _FakeClient(
        [
            _api_error(404, "API Gateway not found", "NOT_FOUND"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with caplog.at_level("INFO", logger="src.gemini_client"):
        assert client.generate_json("Extract facts.") == {"facts": []}

    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2
    assert "API Gateway not found" in caplog.text
    assert "Retrying in 1 seconds" in caplog.text
    assert "Gemini request succeeded" in caplog.text


def test_generate_json_retries_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sdk_client = _FakeClient(
        [
            TimeoutException("read timed out"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with caplog.at_level("INFO", logger="src.gemini_client"):
        assert client.generate_json("Extract facts.") == {"facts": []}

    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2
    assert "Gemini request timed out" in caplog.text


def test_generate_json_retries_sdk_interaction_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sdk_client = _FakeClient(
        [
            _interaction_timeout_error(),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with caplog.at_level("INFO", logger="src.gemini_client"):
        assert client.generate_json("Extract facts.") == {"facts": []}

    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2
    assert "Gemini request timed out" in caplog.text


def test_generate_json_retries_builtin_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk_client = _FakeClient(
        [
            TimeoutError("request deadline exceeded"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    assert client.generate_json("Extract facts.") == {"facts": []}
    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2


def test_generate_json_retries_transient_gateway_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk_client = _FakeClient(
        [
            _api_error(502, "Bad gateway", "BAD_GATEWAY"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    assert client.generate_json("Extract facts.") == {"facts": []}
    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2


def test_generate_json_retries_interactions_api_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    sdk_client = _FakeClient(
        [
            _interactions_api_error(503, "Service Unavailable"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with caplog.at_level("INFO", logger="src.gemini_client"):
        assert client.generate_json("Extract facts.") == {"facts": []}

    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2
    assert "HTTP 503" in caplog.text
    assert "Retrying in 1 seconds" in caplog.text


def test_generate_json_retries_interactions_gateway_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sdk_client = _FakeClient(
        [
            _interactions_api_error(404, "API Gateway not found"),
            _FakeResponse(output_text='{"facts": []}'),
        ]
    )
    delays: list[float] = []
    monkeypatch.setattr(gemini_client.time, "sleep", delays.append)
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    assert client.generate_json("Extract facts.") == {"facts": []}
    assert delays == [1.0]
    assert len(sdk_client.interactions.calls) == 2


def test_generate_json_does_not_retry_non_429_api_errors(tmp_path: Path) -> None:
    sdk_client = _FakeClient([APIError(403, {"error": {"message": "Forbidden"}})])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with pytest.raises(APIError) as error:
        client.generate_json("Extract facts.")

    assert error.value.code == 403
    assert len(sdk_client.interactions.calls) == 1


def test_generate_json_does_not_retry_unrelated_not_found_error(
    tmp_path: Path,
) -> None:
    sdk_client = _FakeClient([_api_error(404, "Model not found", "NOT_FOUND")])
    client = GeminiJsonClient(sdk_client=sdk_client, cache_dir=tmp_path)

    with pytest.raises(APIError) as error:
        client.generate_json("Extract facts.")

    assert error.value.code == 404
    assert len(sdk_client.interactions.calls) == 1
