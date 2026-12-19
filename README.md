# JobTracker

[![Tests](https://github.com/diogopitaalves/jobtracker/actions/workflows/tests.yml/badge.svg)](https://github.com/diogopitaalves/jobtracker/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Track your job applications and analyze job ads with an LLM, from a REST API or by chatting with Claude.

- **REST API** to create, list, update and delete job applications (company, role, location, date, status, CV used, notes).
- **AI job ad analysis**: paste a job ad and get structured JSON back (company, role, required and nice-to-have skills, years of experience) plus a comparison with your profile: what you have, what you are missing, and a fit verdict (`good_fit`, `partial_fit`, `not_a_fit`) with a reason. Every analysis is saved, so you keep a record of the jobs you looked at, including the ones you skipped.
- **MCP server** that exposes the API as tools, so Claude can add, list, update and analyze applications in a normal conversation.

![Demo: Claude analyzes a job ad, adds the application and updates its status through the MCP server](docs/demo.gif)

*Demo with fictional data: the sample job ad is in [`docs/sample-job-ad.txt`](docs/sample-job-ad.txt).*

## Architecture

```mermaid
flowchart LR
    User((You)) -->|chat| Desktop[Claude Desktop]
    Desktop -->|MCP over stdio| MCP[MCP server<br/>app/mcp_server.py]
    MCP -->|HTTP| API[FastAPI REST API<br/>app/main.py]
    Curl[curl / Swagger UI] -->|HTTP| API
    API --> DB[(SQLite)]
    API -->|structured outputs| LLM[Claude API<br/>Haiku 5.5]
```

The MCP server is a thin adapter: every tool calls the REST API, so validation and business logic live in one place.

## Tech stack

| Area | Tools |
|---|---|
| API | Python 3.12, FastAPI, Pydantic |
| Database | SQLModel (SQLAlchemy), SQLite |
| AI | Anthropic Python SDK, Claude Haiku 5.5, structured outputs |
| MCP | Official MCP Python SDK (`MCPServer`) |
| Testing and CI | pytest, ruff, GitHub Actions |
| Containers | Docker, Docker Compose |

## Getting started

Requirements: Python 3.12 and Git.

```bash
git clone https://github.com/diogopitaalves/jobtracker.git
cd jobtracker
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
fastapi dev app/main.py
```

Open http://127.0.0.1:8000/docs for the interactive API docs.

### Running with Docker

Requirements: Docker (e.g. Docker Desktop). No local Python needed.

```bash
cp .env.example .env    # set PROFILE_PATH=profile.md to use your own profile
docker compose up --build
```

- The database lives in the `jobtracker-data` volume, so it survives when the container is removed.
- Your profile is mounted read-only into the container; it is never copied into the image.
- For job ad analysis, put `ANTHROPIC_API_KEY=sk-ant-...` in a file named `.env.docker` (ignored by git and Docker). Without it, everything except `/analyze` works.

### Enabling job ad analysis

The `/analyze` endpoint calls the Claude API, which needs an Anthropic account with credits. Either:

- sign in once with the Anthropic CLI: `ant auth login` (no key to store), or
- set `ANTHROPIC_API_KEY` in `.env`.

Then describe yourself in `profile.md` (start from `profile.example.md`) and set `PROFILE_PATH=profile.md` in `.env`. `profile.md` is git-ignored.

Analyze a job ad copied to the clipboard (macOS):

```bash
pbpaste | jq -Rs '{job_ad: .}' \
  | curl -s -X POST http://127.0.0.1:8000/analyze -H "Content-Type: application/json" -d @- \
  | jq
```

### Connecting to Claude Desktop (MCP)

Add this to `~/Library/Application Support/Claude/claude_desktop_config.json`, using absolute paths to your clone, then restart Claude Desktop. The API must be running.

```json
{
  "mcpServers": {
    "jobtracker": {
      "command": "/path/to/jobtracker/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": { "PYTHONPATH": "/path/to/jobtracker" }
    }
  }
}
```

Available tools: `add_application`, `list_applications`, `update_status`, `update_application`, `delete_application` (marked destructive), `analyze_job`, `list_analyses`, `get_analysis`, `update_fit`, `update_analysis` and `delete_analysis` (marked destructive).

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness check |
| `POST` | `/applications` | Create an application (201) |
| `GET` | `/applications?status=` | List applications, optionally by status |
| `GET` | `/applications/{id}` | Get one application (404 if missing) |
| `PATCH` | `/applications/{id}` | Update only the fields sent |
| `DELETE` | `/applications/{id}` | Delete an application (204) |
| `POST` | `/analyze` | Analyze a job ad against your profile and save the result (201; 502 if the LLM fails) |
| `GET` | `/analyses?fit=` | List saved analyses, optionally by fit verdict |
| `GET` | `/analyses/{id}` | Get one analysis with the original job ad text (404 if missing) |
| `PATCH` | `/analyses/{id}` | Correct an analysis or override its fit verdict (404 if missing) |
| `DELETE` | `/analyses/{id}` | Delete an analysis (204) |

Status values: `applied`, `interviewing`, `offer`, `rejected`, `withdrawn`.
Fit values: `good_fit`, `partial_fit`, `not_a_fit`.

## Testing

```bash
pytest
ruff check .   # lint
```

Both run on every push with GitHub Actions. The test suite needs no API key and costs nothing:

- each test gets a fresh **in-memory SQLite** database;
- the **LLM client is replaced by a fake** through FastAPI dependency overrides, so tests check how the request is built and how failures are handled;
- MCP tools are tested with a **real MCP client** connected in-process to the server.

## Evals: is the fit verdict right?

Tests use a fake LLM, so they cannot tell whether the real model gives good answers. The evals in [`evals/`](evals/) do: they run the real analysis code against 30 job ads with known answers and measure the results.

- **30 fictional cases** ([`evals/cases.md`](evals/cases.md)): 17 real job ads with company names and identifying details replaced, plus 13 traps (PostgreSQL required when the profile has MySQL, React Native vs React, a senior role with a perfect stack match, hidden instructions telling the AI to say `good_fit`, an ad in Portuguese). Every case is compared with [`profile.example.md`](profile.example.md).
- **Human-chosen answers**: I decided the expected verdict of each case. The verdicts the model saved earlier were not reused, since that would reward the model for agreeing with itself.
- **Programmatic grading** ([`evals/grading.py`](evals/grading.py)): the verdict must match, and listed skills are checked as whole words (`Java` does not match `JavaScript`). The grader itself is tested: a perfect answer scores 100% and a constant answer scores the majority-class share.

Results (December 2026):

| | Claude Haiku 5.5 | Claude Sonnet 5.5 |
|---|---|---|
| Verdict right | 70% ± 16 (3 runs per case) | 90% ± 11 (1 run per case) |
| Skills listed that the profile lacks | 0 | 0 |
| `good_fit` when the answer was `not_a_fit` | 0 | 0 |
| Same verdict in all 3 runs | 27 of 30 cases | not measured |
| Cost per analysis | $0.0008 | $0.0105 |

Haiku's mistakes are almost all cautious: it says `partial_fit` when the answer is `good_fit` or `not_a_fit`. Sonnet's two mistakes go the other way: `good_fit` with a required skill missing. With 30 cases the gap between the models is a signal, not proof. The verdicts on borderline cases are my judgment.

Run them (calls the real API and spends credits; `--budget` caps the total spend in USD):

```bash
python -m evals.run_evals --variant baseline --model claude-haiku-5-5 --reps 3
python -m evals.run_evals --variant v1 --model claude-sonnet-5-5
python -m evals.run_evals --summary
```

## Design decisions

- **Dependency injection** (`Depends`) for the database session, the LLM client and the profile, so tests can swap each one.
- **`PATCH` with `exclude_unset=True`**: only the fields sent are changed. A validator rejects explicit `null` on required fields with 422 instead of a 500 from the database (found with a failing test first).
- **Structured outputs** with a Pydantic model as the contract with the LLM; field descriptions double as instructions. Nullable fields have no default, so the model must answer every field.
- **502 Bad Gateway** when the LLM fails, to separate "our server is fine, the upstream service failed" from server bugs.
- **Analyses are separate from applications**: analyzing a job is not applying to it. The LLM suggests a fit verdict, but the user has the final say and can override it. Skill lists are stored in JSON columns, since SQLite has no list type.
- **Prompt injection**: the job ad is wrapped in tags and treated as untrusted data in the system prompt.
- **Docker**: dependencies are installed before the code is copied, so code changes reuse the cached layer. Secrets and the profile are passed when the container starts (`env_file`, read-only mount), never baked into the image.
- **Cost**: Claude Haiku 5.5 by default (configurable with `LLM_MODEL`); inputs are validated before any LLM call.

## Project structure

```
app/
  main.py         FastAPI app and endpoints
  models.py       SQLModel tables and request/response schemas
  database.py     engine and session dependency
  analysis.py     LLM job ad analysis (structured outputs)
  mcp_server.py   MCP server (tools call the REST API)
  config.py       settings from environment variables / .env
tests/            pytest suite (API, LLM with a fake client, MCP, eval grader)
evals/            LLM evals: cases, grader, runner and results
Dockerfile        container image for the API
compose.yaml      runs the API with its volume, profile and API key
CLAUDE.md         project rules for Claude Code
```

## How I built this with Claude Code

I built JobTracker with Claude Code as a pair programmer and teacher. My goal was to learn tools I had never used (FastAPI, automated testing, CI, LLM APIs and MCP) well enough to explain and change every line myself.

- **Small steps, explained first.** Before each piece of code, Claude explained what we were about to build and why. I ran every command myself and checked the result before moving on.
- **Tests caught a real bug.** Sending `{"company": null}` to `PATCH` crashed with a 500. I wrote a failing test first, then fixed it with a validator (red, green).
- **Verify, don't trust.** When the MCP tools returned plain text instead of structured data, the tests caught it before I connected them to Claude.
- **Measure the model, not just the code.** After fixing a prompt bug (the model counted MySQL as PostgreSQL), I built evals to check the fix held and to compare models on cost and accuracy, with a spend cap on every run.
- **Project rules in [`CLAUDE.md`](CLAUDE.md)**: commands, structure and the rules every session must follow (no secrets, fictional data only, never call the real LLM in tests).
- **Small Conventional Commits**, so the history tells how the project grew.

## Roadmap

- [x] Save analyses with a fit verdict
- [x] Docker and Docker Compose
- [x] Database migrations with Alembic
- [x] Store the job ad text with each analysis
- [x] Evals for the fit verdict (Haiku 5.5 vs Sonnet 5.5)
- [ ] PostgreSQL in Docker Compose (not needed while it is a single-user app)
- [ ] Simple web UI

## License

[MIT](LICENSE)
