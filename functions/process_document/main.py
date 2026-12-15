"""HTTP entry point for processing an uploaded sustainability report."""

import json
import logging
import tempfile
from pathlib import Path
from typing import Protocol

import functions_framework

from src.pipeline import process_document

logger = logging.getLogger(__name__)


class _UploadedFile(Protocol):
    filename: str | None

    def save(self, destination: str | Path) -> None: ...


class _UploadedFiles(Protocol):
    def get(self, key: str) -> _UploadedFile | None: ...


class _HttpRequest(Protocol):
    method: str
    files: _UploadedFiles


@functions_framework.http
def process_document_http(
    request: _HttpRequest,
) -> tuple[str, int, dict[str, str]]:
    """Validate an HTTP PDF upload and return its saved document ID."""
    if request.method != "POST":
        return _json_response({"error": "Use POST to upload a PDF."}, 405)

    uploaded_file = request.files.get("file")
    if uploaded_file is None:
        return _json_response({"error": "A PDF file field is required."}, 400)

    raw_filename = uploaded_file.filename or ""
    filename = Path(raw_filename.replace("\\", "/")).name
    if not filename or Path(filename).suffix.casefold() != ".pdf":
        return _json_response({"error": "Upload a file with a .pdf extension."}, 400)

    try:
        with tempfile.TemporaryDirectory(prefix="disclosure-function-") as temp_dir:
            pdf_path = Path(temp_dir) / "uploaded-report.pdf"
            uploaded_file.save(pdf_path)
            if pdf_path.stat().st_size == 0:
                return _json_response({"error": "The uploaded PDF is empty."}, 400)
            document_id = process_document(pdf_path, filename)
    except Exception:
        logger.exception("Document processing failed.")
        return _json_response(
            {"error": "Report processing failed. Check the function logs."},
            500,
        )

    logger.info("HTTP request processed document %s.", document_id)
    return _json_response(
        {"document_id": document_id, "filename": filename},
        200,
    )


def _json_response(
    payload: dict[str, str], status_code: int
) -> tuple[str, int, dict[str, str]]:
    return (
        json.dumps(payload),
        status_code,
        {"Content-Type": "application/json"},
    )
