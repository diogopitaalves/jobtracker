# JobTracker

REST API to track job applications, with an LLM endpoint that analyzes job ads
and an MCP server that exposes the API as tools for Claude.

## Commands

```bash
source .venv/bin/activate            # always work inside the venv (Python 3.12)
pip install -r requirements-dev.txt  # install app + dev dependencies
fastapi dev app/main.py              # run the API with auto-reload on :8000
pytest                               # run all tests (must pass before every commit)
ruff check .                         # lint (must pass before every commit; runs in CI)
python -m app.mcp_server             # run the MCP server (stdio); the API must be running
docker compose up --build            # run the API in Docker (data in the jobtracker-data volume)
python -m evals.run_evals --summary  # print eval results (free); running evals calls the real LLM
```

## Structure

- `app/main.py`: FastAPI app and all HTTP endpoints
- `app/models.py`: SQLModel models (table + create/update/public schemas)
- `app/database.py`: engine and `get_session` dependency
- `app/analysis.py`: job ad analysis with the Claude API (structured outputs)
- `app/mcp_server.py`: MCP server; a thin adapter that calls the REST API over HTTP
- `app/config.py`: settings read from environment variables and `.env`
- `Dockerfile`, `compose.yaml`: container setup; secrets (`.env.docker`) and `profile.md` are passed at runtime, never copied into the image
- `tests/`: pytest suite; in-memory SQLite, fake LLM client, in-process MCP client
- `evals/`: LLM evals for the fit verdict: `cases.json` (30 fictional cases, answers chosen by the user), `grading.py`, `run_evals.py` (spend cap), `results/`

## Rules

- Code, comments, commit messages and docs are in English.
- Commits follow Conventional Commits with a lowercase type (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `ci:`, `refactor:`). Keep them small.
- Never commit secrets. Credentials come from `ant auth login` or `ANTHROPIC_API_KEY` in `.env`, which is git-ignored. Update `.env.example` when adding a setting.
- Only fictional data in the repo (tests, examples, docs, screenshots). The real candidate profile lives in the git-ignored `profile.md`.
- Tests never call the real LLM: override `get_llm_client` with a fake client. CI has no API key on purpose.
- Evals call the real LLM and spend the user's credits: never run them without the user's OK and a `--budget`, and never in CI. Expected answers in `evals/cases.json` are the user's decision; do not change them.
- External dependencies (database session, LLM client, profile) are injected with FastAPI `Depends` so tests can override them.
- Business logic and validation live in the API. MCP tools only call the API; do not duplicate rules there.
- Every new endpoint or MCP tool gets tests, including the error cases (404, 422, 502).
- If code imports a package directly, it must be listed in `requirements.txt`.

## Decisions

- LLM: Claude Haiku 5.5 (`LLM_MODEL` in `.env`), chosen for low cost; the model is configurable. Evals (Dec 2026): Haiku 5.5 70% vs Sonnet 5.5 90% correct verdicts on 30 cases, at ~13x the cost per analysis.
- Database: SQLite for now; `DATABASE_URL` allows switching to PostgreSQL later.
- `PATCH` (partial update with `exclude_unset=True`), not `PUT`, for updates.
