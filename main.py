"""Root entry point that exposes the document-processing HTTP function."""

from functions.process_document.main import process_document_http

__all__ = ["process_document_http"]
