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
