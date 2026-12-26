# Progress

## Active: `bugs/prospects-leads-compose` (from `main` at 8db6440)
- Done: Prospects page and CSV export, `GET /leads/`, docker compose proxy and `.dockerignore`, regression tests
- Done: Prospects Reply button (web and bot share `ThreadsClient.reply_to_post`), checked against a fake Threads API
- Done: access tokens kept out of logs and error texts (`services/http_errors.py`, `httpx` log level in `config.py`)

Next: push and PR, then try one real reply. Later: `known-issues.md`.
