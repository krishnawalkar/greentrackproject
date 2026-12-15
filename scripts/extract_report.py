"""Extract facts from a public sustainability PDF and save them in SQLite."""

import argparse
import json
import logging
from pathlib import Path

from src.db import create_database, save_document_facts
from src.extract import extract_facts
from src.pdf_reader import read_pdf_pages

logger = logging.getLogger(__name__)


def main() -> None:
    """Run page-by-page extraction and print progress and a saved summary."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_path", type=Path)
    parser.add_argument(
        "--page",
        type=int,
        help="Optional one-indexed page to process instead of the full PDF.",
    )
    args = parser.parse_args()

    pages = read_pdf_pages(args.pdf_path)
    logger.info(
        "Read %s page(s) from %s.",
        len(pages),
        args.pdf_path.name,
    )
    if not any(page.text for page in pages):
        raise ValueError("The PDF has no selectable text; scanned PDFs are unsupported.")
    if args.page is not None:
        if args.page < 1 or args.page > len(pages):
            raise ValueError(
                f"Page {args.page} is outside the PDF page range 1-{len(pages)}."
            )
        pages_to_process = [pages[args.page - 1]]
    else:
        pages_to_process = pages

    logger.info("Starting extraction for %s page(s).", len(pages_to_process))
    facts = extract_facts(pages_to_process)
    logger.info("Extraction finished with %s validated fact(s).", len(facts))
    engine = create_database()
    try:
        document_id = save_document_facts(
            engine,
            filename=args.pdf_path.name,
            page_count=len(pages),
            facts=facts,
        )
        logger.info("Saved document and facts to SQLite (document ID: %s).", document_id)
    finally:
        engine.dispose()

    print(
        json.dumps(
            {
                "document_id": document_id,
                "filename": args.pdf_path.name,
                "page_count": len(pages),
                "facts_saved": len(facts),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
