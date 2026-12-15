# CDP-style Disclosure Assistant

A learning project that turns a public sustainability-report PDF into evidence-backed draft disclosure answers for human review.

## Project status

Phase 5 has shifted to Supabase Postgres with the Python application and HTTP function running locally. No Google Cloud resources are being created.

## Local setup

Python 3.11 or newer and Git are required. From the project root, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
```

Install the pinned dependencies and create your local environment file:

```powershell
$env:DISABLE_SQLALCHEMY_CEXT = "1"
.\.venv\Scripts\python.exe -m pip install --no-binary SQLAlchemy -r requirements.txt
Remove-Item Env:\DISABLE_SQLALCHEMY_CEXT
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The source build flag disables SQLAlchemy's optional compiled helpers because this Windows environment blocks those wheel modules; SQLAlchemy's pure-Python implementation works normally.

Add your AI Studio key to `.env` only when you are ready to make a Gemini request. Never commit `.env`.

## Phase 1: PDF and Gemini

Place a public, text-based sustainability report PDF in `data/sample_reports/`. From the project root, run the focused tests:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

To process one page using Gemini, set the API key in `.env`, then run:

```powershell
.\.venv\Scripts\python.exe -m scripts.phase1_demo .\data\sample_reports\public_report.pdf --page 1
```

Run the same command again to read the response from the local cache instead of calling Gemini again.

## Phase 2: Fact extraction and SQLite

The extractor validates Gemini output and requires every fact's quoted source text and page number to match the page being processed. The supplied sample has six text-bearing pages, so process the full report to look for facts beyond its first page:

```powershell
.\.venv\Scripts\python.exe -m scripts.extract_report .\data\sample_reports\samplereport.pdf
```

Use `--page 2` to process only one page when testing. The command reports the SQLite document ID and saved fact count. The default database is `data/disclosure_assistant.db`; Gemini responses are cached by model and prompt.

To inspect stored evidence for the sample report:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; connection = sqlite3.connect('data/disclosure_assistant.db'); print(*connection.execute('SELECT name, value, unit, page, source_text FROM facts').fetchall(), sep='\n'); connection.close()"
```

## Phase 3: Grounded answer drafts

The app's 15 original disclosure questions and fact-name matching terms are in `data/questions.yaml`. Draft answers for a document ID printed by the Phase 2 command:

```powershell
.\.venv\Scripts\python.exe -m scripts.draft_answers cf416e93-cbca-45a2-ad09-9ff3bea173f5
```

Replace the example ID with your own. Only matching facts and their source passages are sent to Gemini. Questions without matching facts are saved as `Not found in document` with `not_found` confidence and `needs_input` status. Supported answers must quote their cited passage exactly; low-confidence answers are also marked `needs_input`.

Inspect the saved answer records:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('data/disclosure_assistant.db'); rows=c.execute('SELECT question_id, draft_text, confidence, source_page, source_text, status FROM answers WHERE document_id = ?', ('cf416e93-cbca-45a2-ad09-9ff3bea173f5',)).fetchall(); print(*rows, sep='\n'); c.close()"
```

The first database initialization after this phase adds the `answers` table without replacing existing documents or facts.

The CLI prints timestamped progress while running, including each question, Gemini cache hits or misses, request attempts, timeouts, retry delays, and the final save. Gemini calls have a 90-second timeout and retry timeouts and transient 408/429/5xx errors with exponential backoff; SDK-internal retries are disabled so each attempt is logged by the application. A 404 is retried only when its message specifically says the API gateway was not found. Other errors are logged and surfaced immediately.

## Phase 4: Streamlit review

Start the local app from the project root:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app\streamlit_app.py
```

Upload a public, text-based PDF and select **Process report**. When processing finishes, select the report under **Review answers**, inspect its source page and passage, edit each draft if needed, choose **Approve** or **Needs input**, then select **Save review**. The app saves the edit, decision, and review timestamp to the selected database. Stop the local app with `Ctrl+C` in its terminal.

## Phase 5: Supabase Postgres and local Python function

The app and Python HTTP function both reuse `src/pipeline.py`. Create a Supabase project in the dashboard, then open **Connect** and choose **Session pooler** for local development (the session pooler supports IPv4 and prepared statements). Copy the full connection string from the dashboard, percent-encode reserved characters in the password, and add it to `.env`:

```dotenv
DATABASE_BACKEND=supabase
SUPABASE_DATABASE_URL=postgresql://postgres.PROJECT_REF:ENCODED_PASSWORD@POOLER_HOST:5432/postgres
```

Keep the URL secret; never paste it into chat or commit it. The application connects over TLS and creates the four existing tables if needed. If Python reports a certificate-chain verification error, download the project's CA certificate from **Database Settings → SSL Configuration**, save it locally, and set `SUPABASE_SSL_CA_CERT_PATH` in `.env` to that file. Certificate and hostname verification remain enabled. Switch back to `DATABASE_BACKEND=sqlite` to continue using the local database.

The HTTP function reuses the processing pipeline. To run it locally, bound to this computer:

```powershell
.\.venv\Scripts\python.exe -m functions_framework --source main.py --target process_document_http --signature-type http --host 127.0.0.1 --port 8080
```

In another terminal, send a public text-based PDF as multipart field `file`:

```powershell
curl.exe -i -F "file=@.\data\sample_reports\samplereport.pdf" http://127.0.0.1:8080
```

The response contains the saved document ID. This local request uses your configured Gemini Developer API key and writes to the selected database. Automated tests mock Gemini and do not call Google APIs or Supabase.

Supabase hosts the database only in this setup; the Streamlit app and Python function remain local. The database connection string is a privileged server-side credential, so do not put it in browser code or expose the local function on a public network. Supabase plans have different quotas and billing terms; check the current dashboard before creating a project or upgrading. No Supabase project has been created or connected yet.
