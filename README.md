# Hackathon2026

Minimal hackathon skeleton with a Vite, React, and TypeScript frontend and a
uv-managed FastAPI backend. Keep changes small and practical; add infrastructure,
abstractions, and dependencies only when needed.

## Structure

- `frontend/`: React application. Use npm and retain `package-lock.json`.
- `backend/`: Python 3.12+ API. Use uv and retain `uv.lock`.
- `backend/src/backend/main.py`: FastAPI entry point (`backend.main:app`).
- `.agents/skills/`: repository-local agent skills.

API routes use `/api`. Vite proxies them to http://127.0.0.1:8000 during development.
`GET /api/health` returns `{"status":"ok"}`.

## Docker development

Install Docker and Docker Compose, free ports 5173 and 8000, then run from the root:

```sh
docker compose up --build
```

Frontend: http://localhost:5173. API docs: http://localhost:8000/docs.
Proxy health check: http://localhost:5173/api/health.
Both services reload on source changes; dependencies stay in containers.

After dependency or lockfile changes, run `docker compose up --build --renew-anon-volumes`.
Stop and remove containers and anonymous volumes with `docker compose down --volumes`.

## Local development

Requires Node.js 22.12+ (24 recommended), npm, [uv](https://docs.astral.sh/uv/getting-started/installation/),
and Python 3.12 (`uv python install 3.12`). Run each service in its own terminal:

| Directory | Setup | Start |
| --- | --- | --- |
| `backend/` | `uv sync` | `uv run uvicorn backend.main:app --reload` |
| `frontend/` | `npm ci` | `npm run dev` |

Open the URL printed by Vite, normally http://localhost:5173.
Add Python dependencies with `uv add` from `backend/`.

## Checks and deployment

- Frontend, from `frontend/`: `npm run lint && npm run build`.
- Backend, while running: `curl --fail http://localhost:8000/api/health`.
- Production frontend output: `frontend/dist/`. Configure hosting to route `/api`
  to FastAPI; Vite's development proxy does not apply in production.

## Conventions

- Use TypeScript for frontend code and type hints for Python.
- Keep secrets in ignored `.env` files; document required variables in `.env.example`.
- Update this README when setup or commands change.
- Run relevant checks before reporting completion and state anything unverified.
- Add focused tests as application behavior grows.
- Start features on a new branch from the latest `develop`, named
  `feature/<short-kebab-case-description>`. Do not implement features on `develop` or `main`.
- Keep commits focused on one logical change. Use descriptive Conventional Commit
  messages, such as `feat(auth): add user registration` or `fix(api): validate missing request fields`,
  explaining why when it is not obvious.
