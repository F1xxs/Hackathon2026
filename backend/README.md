# Backend

From this directory:

```sh
uv sync
uv run uvicorn backend.main:app --reload
```

The API runs on http://localhost:8000, with interactive docs at `/docs`
and a database health endpoint at `/api/health`. Start PostgreSQL/pgvector and
configure `.env` first; see the [root README](../README.md#configuration) for setup,
privileged access, indexing behavior, and test commands. Knowledge operations live
under `/api/knowledge`; use the generated API docs for request/response examples.
