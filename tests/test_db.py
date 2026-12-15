"""Tests for SQLite document and fact persistence."""

from unittest.mock import Mock

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine

from src.db import (
    _create_supabase_ssl_context,
    _supabase_database_url,
    create_database,
    list_documents,
    load_answers_for_review,
    load_document_facts,
    save_review,
    save_answers,
    save_document_facts,
)
from src.draft import DraftedAnswer
from src.extract import ExtractedFact


@pytest.fixture
def engine() -> Engine:
    database_engine = create_database("sqlite:///:memory:")
    yield database_engine
    database_engine.dispose()


def test_save_document_and_facts_persists_evidence(engine: Engine) -> None:
    fact = ExtractedFact(
        name="Scope 1 emissions",
        value="120",
        unit="tCO2e",
        page=2,
        source_text="Scope 1 emissions were 120 tCO2e.",
    )

    document_id = save_document_facts(
        engine,
        filename="public-report.pdf",
        page_count=3,
        facts=[fact],
    )

    with engine.connect() as connection:
        document = connection.execute(
            text(
                "SELECT filename, page_count, status FROM documents WHERE id = :id"
            ),
            {"id": document_id},
        ).mappings().one()
        stored_fact = connection.execute(
            text(
                """
                SELECT name, value, unit, page, source_text
                FROM facts
                WHERE document_id = :document_id
                """
            ),
            {"document_id": document_id},
        ).mappings().one()

    assert dict(document) == {
        "filename": "public-report.pdf",
        "page_count": 3,
        "status": "processed",
    }
    assert dict(stored_fact) == {
        "name": "Scope 1 emissions",
        "value": "120",
        "unit": "tCO2e",
        "page": 2,
        "source_text": "Scope 1 emissions were 120 tCO2e.",
    }


def test_save_document_without_facts_is_valid(engine: Engine) -> None:
    document_id = save_document_facts(
        engine,
        filename="report.pdf",
        page_count=1,
        facts=[],
    )

    with engine.connect() as connection:
        fact_count = connection.execute(
            text("SELECT COUNT(*) FROM facts WHERE document_id = :id"),
            {"id": document_id},
        ).scalar_one()

    assert fact_count == 0


def test_sqlite_enforces_fact_document_foreign_key(engine: Engine) -> None:
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO facts
                        (id, document_id, name, value, unit, page, source_text)
                    VALUES
                        ('fact-id', 'missing-document', 'name', 'value', '', 1, 'source')
                    """
                )
            )


def test_supabase_url_uses_pg8000_and_tls_compatible_query() -> None:
    database_url = _supabase_database_url(
        "postgresql://postgres.project-ref:secret%2Fpassword"
        "@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
        "?sslmode=require"
    )

    assert database_url.drivername == "postgresql+pg8000"
    assert database_url.username == "postgres.project-ref"
    assert database_url.password == "secret/password"
    assert database_url.host == "aws-0-ap-south-1.pooler.supabase.com"
    assert database_url.port == 5432
    assert database_url.database == "postgres"
    assert "sslmode" not in database_url.query


def test_supabase_url_rejects_non_postgresql_url() -> None:
    with pytest.raises(ValueError, match="must be a PostgreSQL URL"):
        _supabase_database_url("https://example.supabase.co")


def test_supabase_url_rejects_incomplete_connection_string() -> None:
    with pytest.raises(ValueError, match="host, username, and database"):
        _supabase_database_url("postgresql://user@/")


def test_supabase_ssl_context_adds_configured_ca_certificate(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ca_certificate = tmp_path / "supabase-ca.crt"
    ca_certificate.write_text("test certificate", encoding="utf-8")
    context = Mock()
    monkeypatch.setattr("src.db.ssl.create_default_context", lambda: context)
    monkeypatch.setenv("SUPABASE_SSL_CA_CERT_PATH", str(ca_certificate))

    result = _create_supabase_ssl_context()

    assert result is context
    context.load_verify_locations.assert_called_once_with(
        cafile=str(ca_certificate)
    )


def test_supabase_ssl_context_reports_missing_ca_certificate(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing_certificate = tmp_path / "missing-ca.crt"
    monkeypatch.setenv("SUPABASE_SSL_CA_CERT_PATH", str(missing_certificate))

    with pytest.raises(FileNotFoundError, match="Supabase CA certificate"):
        _create_supabase_ssl_context()


def test_database_adds_answers_table_and_preserves_existing_facts(
    tmp_path,
) -> None:
    database_path = tmp_path / "existing.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    first_engine = create_database(database_url)
    fact = ExtractedFact(
        name="Scope 1 emissions",
        value="120",
        unit="tCO2e",
        page=2,
        source_text="Scope 1 emissions were 120 tCO2e.",
    )
    document_id = save_document_facts(
        first_engine, "report.pdf", 3, [fact]
    )
    existing_answer = DraftedAnswer(
        question_id="scope_1_emissions",
        draft_text="Emissions were 120 tCO2e.",
        confidence="high",
        source_page=2,
        source_text="Scope 1 emissions were 120 tCO2e.",
        status="drafted",
    )
    save_answers(first_engine, document_id, [existing_answer])
    first_engine.dispose()

    migrated_engine = create_database(database_url)
    try:
        assert load_document_facts(migrated_engine, document_id) == [fact]
        assert load_answers_for_review(
            migrated_engine, document_id
        )[0].draft_text == existing_answer.draft_text
        with migrated_engine.connect() as connection:
            table_names = connection.execute(
                text(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "ORDER BY name"
                )
            ).scalars().all()
    finally:
        migrated_engine.dispose()

    assert table_names == ["answers", "documents", "facts", "reviews"]


def test_save_answers_and_refresh_existing_question(engine: Engine) -> None:
    document_id = save_document_facts(engine, "report.pdf", 1, [])
    answer = DraftedAnswer(
        question_id="scope_1_emissions",
        draft_text="Not found in document",
        confidence="not_found",
        source_page=None,
        source_text=None,
        status="needs_input",
    )

    save_answers(engine, document_id, [answer])
    save_answers(
        engine,
        document_id,
        [
            answer.model_copy(
                update={
                    "draft_text": "Emissions were 120 tCO2e.",
                    "confidence": "high",
                    "source_page": 1,
                    "source_text": "Emissions were 120 tCO2e.",
                    "status": "drafted",
                }
            )
        ],
    )

    with engine.connect() as connection:
        stored_answers = connection.execute(
            text(
                """
                SELECT question_id, draft_text, confidence, source_page,
                       source_text, status
                FROM answers
                WHERE document_id = :document_id
                """
            ),
            {"document_id": document_id},
        ).mappings().all()

    assert len(stored_answers) == 1
    assert dict(stored_answers[0]) == {
        "question_id": "scope_1_emissions",
        "draft_text": "Emissions were 120 tCO2e.",
        "confidence": "high",
        "source_page": 1,
        "source_text": "Emissions were 120 tCO2e.",
        "status": "drafted",
    }


def test_save_answers_does_not_replace_approved_answer(engine: Engine) -> None:
    document_id = save_document_facts(engine, "report.pdf", 1, [])
    approved_answer = DraftedAnswer(
        question_id="scope_1_emissions",
        draft_text="Approved answer.",
        confidence="high",
        source_page=1,
        source_text="Approved answer.",
        status="approved",
    )
    save_answers(engine, document_id, [approved_answer])
    replacement = approved_answer.model_copy(
        update={
            "draft_text": "Replacement draft.",
            "source_text": "Replacement draft.",
            "status": "drafted",
        }
    )

    save_answers(engine, document_id, [replacement])

    with engine.connect() as connection:
        stored_answer = connection.execute(
            text(
                """
                SELECT draft_text, status
                FROM answers
                WHERE document_id = :document_id
                """
            ),
            {"document_id": document_id},
        ).mappings().one()

    assert dict(stored_answer) == {
        "draft_text": "Approved answer.",
        "status": "approved",
    }


def test_save_review_persists_edit_decision_and_review_history(engine: Engine) -> None:
    document_id = save_document_facts(engine, "report.pdf", 1, [])
    save_answers(
        engine,
        document_id,
        [
            DraftedAnswer(
                question_id="scope_1_emissions",
                draft_text="Original draft.",
                confidence="high",
                source_page=1,
                source_text="Original draft.",
                status="drafted",
            )
        ],
    )
    saved_answer = load_answers_for_review(engine, document_id)[0]

    save_review(engine, saved_answer.id, "Reviewer-edited answer.", "approved")

    reviewed_answer = load_answers_for_review(engine, document_id)[0]
    with engine.connect() as connection:
        review = connection.execute(
            text(
                """
                SELECT reviewer_edit, decision, reviewed_at
                FROM reviews
                WHERE answer_id = :answer_id
                """
            ),
            {"answer_id": saved_answer.id},
        ).mappings().one()

    assert reviewed_answer.draft_text == "Reviewer-edited answer."
    assert reviewed_answer.status == "approved"
    assert dict(review)["reviewer_edit"] == "Reviewer-edited answer."
    assert dict(review)["decision"] == "approved"
    assert dict(review)["reviewed_at"]

    save_review(engine, saved_answer.id, "Second reviewer edit.", "needs_input")
    with engine.connect() as connection:
        history = connection.execute(
            text(
                """
                SELECT reviewer_edit, decision
                FROM reviews
                WHERE answer_id = :answer_id
                """
            ),
            {"answer_id": saved_answer.id},
        ).mappings().all()
    assert {(item["reviewer_edit"], item["decision"]) for item in history} == {
        ("Reviewer-edited answer.", "approved"),
        ("Second reviewer edit.", "needs_input"),
    }


def test_save_review_rejects_unknown_answer_and_invalid_decision(
    engine: Engine,
) -> None:
    with pytest.raises(LookupError, match="Answer not found"):
        save_review(engine, "missing-answer", "Edited", "approved")
    with pytest.raises(ValueError, match="Unsupported review decision"):
        save_review(engine, "missing-answer", "Edited", "reject")  # type: ignore[arg-type]


def test_list_documents_returns_saved_document_metadata(engine: Engine) -> None:
    document_id = save_document_facts(engine, "report.pdf", 2, [])

    documents = list_documents(engine)

    assert len(documents) == 1
    assert documents[0].id == document_id
    assert documents[0].filename == "report.pdf"
    assert documents[0].page_count == 2
    assert documents[0].status == "processed"


def test_load_document_facts_reports_unknown_document(engine: Engine) -> None:
    with pytest.raises(LookupError, match="Document not found"):
        load_document_facts(engine, "missing-document")
