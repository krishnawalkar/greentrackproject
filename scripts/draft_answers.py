"""Draft and save answers for one processed document using matching facts."""

import argparse
import json
import logging
from collections import Counter

from src.db import create_database, load_document_facts, save_answers
from src.draft import draft_answers, load_questions

logger = logging.getLogger(__name__)


def main() -> None:
    """Draft answers for a stored document and print progress and a summary."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document_id", help="Document ID printed by extract_report.")
    args = parser.parse_args()

    logger.info("Starting answer drafting for document %s.", args.document_id)
    engine = create_database()
    try:
        facts = load_document_facts(engine, args.document_id)
        questions = load_questions()
        logger.info(
            "Loaded %s validated fact(s) and %s question(s).",
            len(facts),
            len(questions),
        )
        answers = draft_answers(questions, facts)
        save_answers(engine, args.document_id, answers)
        logger.info("Saved %s answer(s) to SQLite.", len(answers))
    finally:
        engine.dispose()

    print(
        json.dumps(
            {
                "document_id": args.document_id,
                "answers_saved": len(answers),
                "statuses": dict(Counter(answer.status for answer in answers)),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
