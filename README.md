# CDP-style Disclosure Assistant

A learning project that turns a public sustainability-report PDF into evidence-backed draft disclosure answers for human review.

## Project status

Phase 1 (PDF and Gemini basics) implementation is complete. Its live smoke test needs a public text-based PDF and your AI Studio key; the project otherwise proceeds one approved phase at a time. See [docs/AGENT_BRIEF.md](docs/AGENT_BRIEF.md) for the full brief.

## Local setup

Python 3.11 or newer and Git are required. From the project root, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
```

Install the pinned dependencies and create your local environment file:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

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
