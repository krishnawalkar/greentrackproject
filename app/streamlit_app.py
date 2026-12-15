"""Upload public sustainability PDFs and review evidence-backed draft answers."""

import logging
import tempfile
from pathlib import Path

import streamlit as st

from src.db import (
    DocumentSummary,
    ReviewAnswer,
    create_database,
    list_documents,
    load_answers_for_review,
    save_review,
)
from src.draft import load_questions
from src.pipeline import process_document

def _process_upload(filename: str, pdf_bytes: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="disclosure-assistant-") as temp_dir:
        pdf_path = Path(temp_dir) / "uploaded-report.pdf"
        pdf_path.write_bytes(pdf_bytes)
        return process_document(pdf_path, filename)


def _format_document(document: DocumentSummary) -> str:
    return (
        f"{document.filename} - {document.uploaded_at[:10]} "
        f"({document.id[:8]})"
    )


def _render_upload() -> None:
    st.subheader("Upload a report")
    uploaded_file = st.file_uploader(
        "Choose a public, text-based sustainability report PDF",
        type=["pdf"],
        help="Scanned image-only PDFs are not supported.",
    )
    if uploaded_file is None:
        return
    st.caption(f"Selected: {uploaded_file.name}")
    if st.button("Process report", type="primary"):
        with st.spinner("Extracting facts and drafting answers. See terminal for progress logs."):
            document_id = _process_upload(
                uploaded_file.name,
                uploaded_file.getvalue(),
            )
        st.session_state["selected_document_id"] = document_id
        st.success(f"Report processed. Document ID: {document_id}")
        st.rerun()


def _render_answer_review(answer: ReviewAnswer, question_text: str) -> None:
    with st.expander(question_text, expanded=answer.status != "approved"):
        st.caption(
            f"Confidence: {answer.confidence} · "
            f"Current status: {answer.status}"
        )
        if answer.source_page is not None and answer.source_text:
            st.markdown(f"**Source (page {answer.source_page}):**")
            st.write(answer.source_text)
        else:
            st.info("No supporting passage was found in the report.")

        with st.form(key=f"review-{answer.id}"):
            reviewer_edit = st.text_area(
                "Answer",
                value=answer.draft_text,
                key=f"answer-{answer.id}",
            )
            decision = st.radio(
                "Review decision",
                options=["needs_input", "approved"],
                index=1 if answer.status == "approved" else 0,
                format_func=lambda value: (
                    "Approve" if value == "approved" else "Needs input"
                ),
                key=f"decision-{answer.id}",
            )
            submitted = st.form_submit_button("Save review")

        if submitted:
            engine = create_database()
            try:
                save_review(
                    engine,
                    answer.id,
                    reviewer_edit,
                    decision,
                )
            finally:
                engine.dispose()
            st.session_state["review_saved"] = True
            st.rerun()


def _render_review(documents: list[DocumentSummary]) -> None:
    st.subheader("Review answers")
    if not documents:
        st.info("Upload and process a report to begin reviewing answers.")
        return

    document_by_id = {document.id: document for document in documents}
    document_ids = list(document_by_id)
    preferred_id = st.session_state.get("selected_document_id")
    default_index = document_ids.index(preferred_id) if preferred_id in document_ids else 0
    selected_id = st.selectbox(
        "Processed report",
        options=document_ids,
        index=default_index,
        format_func=lambda document_id: _format_document(
            document_by_id[document_id]
        ),
    )

    engine = create_database()
    try:
        answers = load_answers_for_review(engine, selected_id)
    finally:
        engine.dispose()

    if not answers:
        st.info("This report has no draft answers yet.")
        return

    question_text_by_id = {
        question.id: question.text for question in load_questions()
    }
    for answer in answers:
        question_text = question_text_by_id.get(
            answer.question_id,
            f"Question {answer.question_id}",
        )
        _render_answer_review(answer, question_text)


def main() -> None:
    """Render the report upload and human-review workflow."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    st.set_page_config(page_title="Disclosure Assistant")
    st.title("Sustainability Disclosure Assistant")
    st.write(
        "Upload a public sustainability report to create cited draft answers. "
        "Review and edit each answer before approving it."
    )
    if st.session_state.pop("review_saved", False):
        st.success("Review saved.")

    _render_upload()
    st.divider()

    engine = create_database()
    try:
        documents = list_documents(engine)
    finally:
        engine.dispose()
    _render_review(documents)


main()
