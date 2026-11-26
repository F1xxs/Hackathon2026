# Backend

From this directory:

```sh
uv sync
uv run uvicorn backend.main:app --reload
```

The API runs on http://localhost:8000, with interactive docs at `/docs`
and a health endpoint at `/api/health`. See the root README for full setup.
