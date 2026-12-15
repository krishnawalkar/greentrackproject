"""Tests for the disclosure review Streamlit interface."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.db import (
    create_database,
    load_answers_for_review,
    save_answers,
    save_document_facts,
)
from src.draft import DraftedAnswer

APP_PATH = Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"


def test_app_shows_pdf_upload_on_empty_database(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "empty.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")

    app = AppTest.from_file(str(APP_PATH)).run()

    assert not app.exception
    assert app.title[0].value == "Sustainability Disclosure Assistant"
    assert len(app.file_uploader) == 1
    assert app.info[0].value == "Upload and process a report to begin reviewing answers."


def test_app_displays_saved_answer_and_its_evidence(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "review.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("DATABASE_BACKEND", "sqlite")
    engine = create_database(database_url)
    try:
        document_id = save_document_facts(engine, "report.pdf", 2, [])
        save_answers(
            engine,
            document_id,
            [
                DraftedAnswer(
                    question_id="scope_1_emissions",
                    draft_text="Scope 1 emissions were 120 tCO2e.",
                    confidence="high",
                    source_page=2,
                    source_text="Scope 1 emissions were 120 tCO2e.",
                    status="drafted",
                )
            ],
        )
    finally:
        engine.dispose()

    app = AppTest.from_file(str(APP_PATH)).run()

    assert not app.exception
    assert len(app.text_area) == 1
    assert app.text_area[0].value == "Scope 1 emissions were 120 tCO2e."
    assert app.radio[0].value == "needs_input"
    markdown_text = [element.value for element in app.markdown]
    assert any("Source (page 2)" in value for value in markdown_text)
    assert any(
        "Scope 1 emissions were 120 tCO2e." in value
        for value in markdown_text
    )

    app.text_area[0].set_value("Reviewed: 120 tCO2e.")
    app.radio[0].set_value("approved")
    app.button[0].click()
    app.run()

    assert not app.exception
    assert app.radio[0].value == "approved"
    assert any(
        "Current status: approved" in element.value for element in app.caption
    )
    assert any(element.value == "Review saved." for element in app.success)
    engine = create_database(database_url)
    try:
        reviewed_answer = load_answers_for_review(engine, document_id)[0]
        with engine.connect() as connection:
            review = connection.exec_driver_sql(
                "SELECT reviewer_edit, decision FROM reviews"
            ).one()
    finally:
        engine.dispose()

    assert reviewed_answer.draft_text == "Reviewed: 120 tCO2e."
    assert reviewed_answer.status == "approved"
    assert tuple(review) == ("Reviewed: 120 tCO2e.", "approved")
