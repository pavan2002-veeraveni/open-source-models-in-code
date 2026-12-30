# Trace evidence

Runtime traces are stored in the configured SQLite database and can be retrieved with `GET /api/v1/runs/{run_id}/traces`. The `fixtures/` JSON files are explicitly illustrative test fixtures, not captured provider executions. Save real, sanitized execution traces here after running against Ollama and the hosted provider; do not save prompts containing personal or confidential data.
