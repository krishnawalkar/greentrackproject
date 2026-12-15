"""Create the local SQL database and persist documents with extracted facts."""

import os
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from sqlite3 import Connection as SQLiteConnection
from typing import TYPE_CHECKING, Literal, Protocol, Sequence
from uuid import uuid4

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine, URL, make_url

from src.config import (
    get_database_backend,
    get_database_url,
    get_supabase_database_url,
)

if TYPE_CHECKING:
    from src.extract import ExtractedFact

_CREATE_DOCUMENTS = """
CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(36) PRIMARY KEY,
    filename TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    page_count INTEGER NOT NULL CHECK (page_count >= 0),
    status TEXT NOT NULL
)
"""

_CREATE_FACTS = """
CREATE TABLE IF NOT EXISTS facts (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL,
    name TEXT NOT NULL,
    value TEXT NOT NULL,
    unit TEXT NOT NULL,
    page INTEGER NOT NULL CHECK (page > 0),
    source_text TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents (id)
)
"""

_CREATE_ANSWERS = """
CREATE TABLE IF NOT EXISTS answers (
    id VARCHAR(36) PRIMARY KEY,
    document_id VARCHAR(36) NOT NULL,
    question_id TEXT NOT NULL,
    draft_text TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (
        confidence IN ('high', 'medium', 'low', 'not_found')
    ),
    source_page INTEGER CHECK (source_page IS NULL OR source_page > 0),
    source_text TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('drafted', 'approved', 'needs_input')
    ),
    UNIQUE (document_id, question_id),
    FOREIGN KEY (document_id) REFERENCES documents (id)
)
"""

_CREATE_REVIEWS = """
CREATE TABLE IF NOT EXISTS reviews (
    id VARCHAR(36) PRIMARY KEY,
    answer_id VARCHAR(36) NOT NULL,
    reviewer_edit TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approved', 'needs_input')),
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY (answer_id) REFERENCES answers (id)
)
"""


@dataclass(frozen=True)
class DocumentSummary:
    """Document metadata used to choose a report in the review interface."""

    id: str
    filename: str
    uploaded_at: str
    page_count: int
    status: str


@dataclass(frozen=True)
class ReviewAnswer:
    """An answer and evidence passage shown to the human reviewer."""

    id: str
    question_id: str
    draft_text: str
    confidence: str
    source_page: int | None
    source_text: str | None
    status: str


class _FactRecord(Protocol):
    name: str
    value: str
    unit: str
    page: int
    source_text: str


class _AnswerRecord(Protocol):
    question_id: str
    draft_text: str
    confidence: str
    source_page: int | None
    source_text: str | None
    status: str


def create_database(database_url: str | None = None) -> Engine:
    """Create the database tables and return a ready-to-use SQLAlchemy engine."""
    if database_url is not None:
        engine = create_engine(database_url)
    elif get_database_backend() == "supabase":
        engine = create_engine(
            _supabase_database_url(get_supabase_database_url()),
            connect_args={"ssl_context": _create_supabase_ssl_context()},
            pool_pre_ping=True,
        )
    else:
        engine = create_engine(get_database_url())
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)

    with engine.begin() as connection:
        connection.execute(text(_CREATE_DOCUMENTS))
        connection.execute(text(_CREATE_FACTS))
        connection.execute(text(_CREATE_ANSWERS))
        connection.execute(text(_CREATE_REVIEWS))
    return engine


def _supabase_database_url(connection_string: str) -> URL:
    url = make_url(connection_string)
    if url.drivername not in ("postgres", "postgresql", "postgresql+pg8000"):
        raise ValueError("SUPABASE_DATABASE_URL must be a PostgreSQL URL.")
    if not url.host or not url.username or not url.database:
        raise ValueError(
            "SUPABASE_DATABASE_URL must include a host, username, and database."
        )
    query = {
        key: value
        for key, value in url.query.items()
        if key.casefold() not in ("ssl", "sslmode")
    }
    return url.set(drivername="postgresql+pg8000", query=query)


def _create_supabase_ssl_context() -> ssl.SSLContext:
    """Create a verifying TLS context and add the optional Supabase CA cert."""
    context = ssl.create_default_context()
    ca_cert_path = os.getenv("SUPABASE_SSL_CA_CERT_PATH", "").strip()
    if ca_cert_path:
        certificate_path = Path(ca_cert_path).expanduser()
        if not certificate_path.is_file():
            raise FileNotFoundError(
                f"Supabase CA certificate does not exist: {certificate_path}"
            )
        context.load_verify_locations(cafile=str(certificate_path))
    return context


def save_document_facts(
    engine: Engine,
    filename: str,
    page_count: int,
    facts: Sequence[_FactRecord],
) -> str:
    """Store one processed document and its extracted facts in one transaction."""
    document_id = str(uuid4())
    uploaded_at = datetime.now(timezone.utc).isoformat()
    fact_rows = [
        {
            "id": str(uuid4()),
            "document_id": document_id,
            "name": fact.name,
            "value": fact.value,
            "unit": fact.unit,
            "page": fact.page,
            "source_text": fact.source_text,
        }
        for fact in facts
    ]

    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO documents
                    (id, filename, uploaded_at, page_count, status)
                VALUES
                    (:id, :filename, :uploaded_at, :page_count, :status)
                """
            ),
            {
                "id": document_id,
                "filename": filename,
                "uploaded_at": uploaded_at,
                "page_count": page_count,
                "status": "processed",
            },
        )
        if fact_rows:
            connection.execute(
                text(
                    """
                    INSERT INTO facts
                        (id, document_id, name, value, unit, page, source_text)
                    VALUES
                        (:id, :document_id, :name, :value, :unit, :page, :source_text)
                    """
                ),
                fact_rows,
            )
    return document_id


def load_document_facts(engine: Engine, document_id: str) -> list["ExtractedFact"]:
    """Load validated facts for a known document, preserving page evidence."""
    from src.extract import ExtractedFact

    with engine.connect() as connection:
        document_exists = connection.execute(
            text("SELECT 1 FROM documents WHERE id = :id"),
            {"id": document_id},
        ).scalar_one_or_none()
        if document_exists is None:
            raise LookupError(f"Document not found: {document_id}")
        rows = connection.execute(
            text(
                """
                SELECT name, value, unit, page, source_text
                FROM facts
                WHERE document_id = :document_id
                ORDER BY page, name
                """
            ),
            {"document_id": document_id},
        ).mappings()
        return [ExtractedFact.model_validate(dict(row)) for row in rows]


def list_documents(engine: Engine) -> list[DocumentSummary]:
    """Return stored documents newest first for the review interface."""
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT id, filename, uploaded_at, page_count, status
                FROM documents
                ORDER BY uploaded_at DESC, id
                """
            )
        ).mappings()
        return [DocumentSummary(**dict(row)) for row in rows]


def load_answers_for_review(
    engine: Engine, document_id: str
) -> list[ReviewAnswer]:
    """Load answer drafts and source evidence for one stored document."""
    with engine.connect() as connection:
        document_exists = connection.execute(
            text("SELECT 1 FROM documents WHERE id = :id"),
            {"id": document_id},
        ).scalar_one_or_none()
        if document_exists is None:
            raise LookupError(f"Document not found: {document_id}")
        rows = connection.execute(
            text(
                """
                SELECT id, question_id, draft_text, confidence, source_page,
                       source_text, status
                FROM answers
                WHERE document_id = :document_id
                ORDER BY question_id
                """
            ),
            {"document_id": document_id},
        ).mappings()
        return [ReviewAnswer(**dict(row)) for row in rows]


def save_answers(
    engine: Engine,
    document_id: str,
    answers: Sequence[_AnswerRecord],
) -> None:
    """Insert or refresh one draft per question without duplicating answer rows."""
    with engine.begin() as connection:
        for answer in answers:
            existing_id = connection.execute(
                text(
                    """
                    SELECT id FROM answers
                    WHERE document_id = :document_id
                      AND question_id = :question_id
                    """
                ),
                {
                    "document_id": document_id,
                    "question_id": answer.question_id,
                },
            ).scalar_one_or_none()
            values = {
                "id": str(uuid4()) if existing_id is None else existing_id,
                "document_id": document_id,
                "question_id": answer.question_id,
                "draft_text": answer.draft_text,
                "confidence": answer.confidence,
                "source_page": answer.source_page,
                "source_text": answer.source_text,
                "status": answer.status,
            }
            if existing_id is None:
                connection.execute(
                    text(
                        """
                        INSERT INTO answers (
                            id, document_id, question_id, draft_text, confidence,
                            source_page, source_text, status
                        ) VALUES (
                            :id, :document_id, :question_id, :draft_text, :confidence,
                            :source_page, :source_text, :status
                        )
                        """
                    ),
                    values,
                )
            else:
                connection.execute(
                    text(
                        """
                        UPDATE answers
                        SET draft_text = :draft_text,
                            confidence = :confidence,
                            source_page = :source_page,
                            source_text = :source_text,
                            status = :status
                        WHERE id = :id
                          AND status != 'approved'
                        """
                    ),
                    values,
                )


def save_review(
    engine: Engine,
    answer_id: str,
    reviewer_edit: str,
    decision: Literal["approved", "needs_input"],
) -> None:
    """Persist a reviewer decision and the edited answer in one transaction."""
    if decision not in ("approved", "needs_input"):
        raise ValueError(f"Unsupported review decision: {decision}")

    reviewed_at = datetime.now(timezone.utc).isoformat()
    with engine.begin() as connection:
        result = connection.execute(
            text(
                """
                UPDATE answers
                SET draft_text = :reviewer_edit, status = :decision
                WHERE id = :answer_id
                """
            ),
            {
                "reviewer_edit": reviewer_edit,
                "decision": decision,
                "answer_id": answer_id,
            },
        )
        if result.rowcount != 1:
            raise LookupError(f"Answer not found: {answer_id}")
        connection.execute(
            text(
                """
                INSERT INTO reviews
                (id, answer_id, reviewer_edit, decision, reviewed_at)
                VALUES
                (:id, :answer_id, :reviewer_edit, :decision, :reviewed_at)
                """
            ),
            {
                "id": str(uuid4()),
                "answer_id": answer_id,
                "reviewer_edit": reviewer_edit,
                "decision": decision,
                "reviewed_at": reviewed_at,
            },
        )


def _enable_sqlite_foreign_keys(
    dbapi_connection: SQLiteConnection, _connection_record: object
) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
