# KeralaAgent

Malayalam-first voice assistant platform. Read the full overview, architecture and
milestones before planning work:

@PROJECT.md

## Rules

- Build one milestone at a time; ask before starting the next.
- Write tests and type hints for every module.
- Keep each service independently runnable via Docker.
- Never hardcode secrets; use .env and .env.example.
- After each feature, update docs/ and the README.
- Prefer small, reviewable commits.

## Status

Milestone 4 (live prices, sea warnings and web search) is built, except for the schemes RAG tool:
scheme questions use web search. Only free services are used, because there is no budget:
Google Gemini for speech-to-text and the language model, Piper (`services/tts`) for speech, and
Tavily for web search. Without `GEMINI_API_KEY` the gateway runs in stub mode. Tests never call real
services.

Every fact must come from a tool, and figures are checked against the results. The rules live in
`prompt.py`, `graph.py` and `figures.py` in `services/agent/agent`. After changing the prompt,
model or tools, ask the running app real Malayalam questions and compare the answers with the raw
tool results: unit tests cannot catch wrong answers. Each question uses the free daily
limits (web searches: 1,000 a month), so ask only as many as needed.

## Commands

Python services, from any folder in `services` or `mcp_servers` (each has its own `.venv`,
Python 3.14):

- Tests: `python -m pytest`
- Lint and types: `python -m ruff check .` and `python -m mypy`

Web, from `apps/web`:

- Tests: `npm test`
- Types: `npm run typecheck`
- Build: `npm run build`

Whole stack, from the root: `docker compose up --build`
