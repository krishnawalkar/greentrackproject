# CDP-style Disclosure Assistant

A learning project that turns a public sustainability-report PDF into evidence-backed draft disclosure answers for human review.

## Project status

Phase 0 setup is in progress. The project will be built one approved phase at a time; see [docs/AGENT_BRIEF.md](docs/AGENT_BRIEF.md) for the full brief.

## Local setup

Python 3.11 or newer and Git are required. From the project root, create and activate a virtual environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python --version
```

Copy `.env.example` to `.env` and add your own Gemini API key only when the Gemini phase begins. Never commit `.env`.

Dependencies and run/test commands will be documented here as each phase adds them.
