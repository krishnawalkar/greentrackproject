# Learning Log

## Phase 0 - Setup

- A virtual environment keeps a project's Python packages separate from other projects.
- `.gitignore` prevents local environments, generated data, and secrets from being committed.
- The `.env.example` file documents required settings without containing real credentials.
- Interview question: What problem does a virtual environment solve, and why should `.env` be excluded from Git?

## Phase 1 - PDF and Gemini basics

- `pypdf` extracts selectable page text; retaining one-indexed page numbers keeps evidence citations tied to the source report.
- Google's current Python SDK recommends `client.interactions.create()` for new code and supports JSON-schema output.
- The SDK's default retry policy is disabled, so the wrapper explicitly retries only HTTP 429 errors with exponential backoff.
- Cache keys include the model, prompt, and response format, so repeated requests avoid another API call while changed inputs get a new entry.
- Interview question: How does a content-addressed response cache reduce both API calls and the risk of reusing a result for a different prompt?

## Phase 2 - Fact extraction and SQLite

- Pydantic validates required fact fields, positive page numbers, and rejects unexpected fields before facts are saved.
- The extractor checks that each citation belongs to the page and that its normalized source passage appears in that page's text.
- Parameterized SQL and UUID text keys keep the SQLite tables portable to PostgreSQL without embedding user data in SQL strings.
- The Windows policy blocked SQLAlchemy's compiled wheel helpers; building the approved package with its `DISABLE_SQLALCHEMY_CEXT` option provided the supported pure-Python implementation.
- Interview question: How do schema validation and source-passage checks reduce the chance of storing unsupported facts?
- Live smoke test: `samplereport.pdf`, page 2, saved 3 validated facts in SQLite.

## Phase 3 - Grounded answer drafting

- The question YAML stores our own wording and matching terms, keeping the fixed questionnaire editable without changing Python code.
- The draft step sends only facts whose names match a question; unanswered questions become `Not found in document` without a model call.
- Drafted answers must exactly quote a supplied source passage and cite its matching page; invalid citations are rejected instead of saved.
- SQLite adds the answers table with checks for confidence and review status while preserving the existing documents and facts.
- Interview question: How does limiting each model request to matching evidence help prevent unsupported disclosure answers?

## Phase 4 - Streamlit review UI

- Streamlit reruns a Python script as widgets change; forms keep each answer edit and decision together until the reviewer saves it.
- The review page shows the evidence page and source passage alongside confidence and draft status so approvals can be checked against the report.
- A review writes the edited answer, decision, and timestamp to SQLite; repeated reviews are retained as history.
- The UI delegates document work to one pipeline function, which keeps extraction, drafting, and persistence reusable for a later deployment.
- Upload processing uses a temporary PDF file and stores only the report filename, extracted facts, answers, and review data in the database.
- Interview question: How does keeping a reviewer decision separate from a model draft support accountability and audit history?

## Phase 5 - Supabase Postgres with local Python

- SQLAlchemy can reuse the same parameterized SQL for SQLite and PostgreSQL, keeping database selection in configuration.
- Supabase recommends its shared session pooler for local development when the client network may be IPv4-only; the dashboard supplies the full host and username.
- TLS protects database traffic, while the connection string remains a server-side secret in `.env`.
- The Functions Framework runs the existing Python pipeline on localhost; Supabase hosts the database, not this Python function.
- Interview question: Why must a database connection string never be placed in frontend code?
