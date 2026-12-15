"""Process a sustainability report into stored facts and draft answers."""

import logging
from pathlib import Path

from src.db import create_database, save_answers, save_document_facts
from src.draft import draft_answers, load_questions
from src.extract import extract_facts
from src.pdf_reader import read_pdf_pages

logger = logging.getLogger(__name__)


def process_document(pdf_path: str | Path, filename: str) -> str:
    """Extract, draft, and save one report, returning its database ID."""
    pages = read_pdf_pages(pdf_path)
    if not any(page.text for page in pages):
        raise ValueError(
            "The uploaded PDF has no selectable text. Scanned PDFs are "
            "not supported."
        )

    logger.info(
        "Processing uploaded report %s (%s page(s)).", filename, len(pages)
    )
    facts = extract_facts(pages)
    answers = draft_answers(load_questions(), facts)

    engine = create_database()
    try:
        document_id = save_document_facts(
            engine,
            filename=filename,
            page_count=len(pages),
            facts=facts,
        )
        save_answers(engine, document_id, answers)
    finally:
        engine.dispose()
    logger.info(
        "Saved document %s with %s fact(s) and %s answer(s).",
        document_id,
        len(facts),
        len(answers),
    )
    return document_id
