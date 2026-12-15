"""Tests for the HTTP Cloud Function request and response behavior."""

import json
from pathlib import Path

import pytest

from functions.process_document import main


class _UploadedFile:
    def __init__(self, filename: str, content: bytes) -> None:
        self.filename = filename
        self.content = content

    def save(self, destination: str | Path) -> None:
        Path(destination).write_bytes(self.content)


class _HttpRequest:
    def __init__(self, method: str, files: dict[str, _UploadedFile]) -> None:
        self.method = method
        self.files = files


def test_entrypoint_requires_post_and_pdf_file() -> None:
    get_response = main.process_document_http(_HttpRequest("GET", {}))
    empty_response = main.process_document_http(_HttpRequest("POST", {}))

    assert get_response[1] == 405
    assert json.loads(get_response[0])["error"] == "Use POST to upload a PDF."
    assert empty_response[1] == 400
    assert json.loads(empty_response[0])["error"] == (
        "A PDF file field is required."
    )


def test_entrypoint_processes_pdf_and_returns_document_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def process_document(pdf_path: Path, filename: str) -> str:
        captured["path_exists"] = pdf_path.is_file()
        captured["content"] = pdf_path.read_bytes()
        captured["filename"] = filename
        return "saved-document-id"

    monkeypatch.setattr(main, "process_document", process_document)

    response, status_code, headers = main.process_document_http(
        _HttpRequest(
            "POST",
            {"file": _UploadedFile(r"..\annual-report.pdf", b"%PDF-1.7")},
        )
    )

    assert status_code == 200
    assert headers["Content-Type"] == "application/json"
    assert captured == {
        "path_exists": True,
        "content": b"%PDF-1.7",
        "filename": "annual-report.pdf",
    }
    assert json.loads(response) == {
        "document_id": "saved-document-id",
        "filename": "annual-report.pdf",
    }


def test_entrypoint_logs_processing_errors_without_returning_traceback(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail_processing(_pdf_path: Path, _filename: str) -> str:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(main, "process_document", fail_processing)

    response, status_code, _headers = main.process_document_http(
        _HttpRequest("POST", {"file": _UploadedFile("report.pdf", b"%PDF")})
    )

    assert status_code == 500
    assert "internal detail" not in response
    assert "Document processing failed." in caplog.text
