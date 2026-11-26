# Project guidance

This is an initial hackathon skeleton. Keep changes small and practical.
Avoid adding infrastructure, abstractions, or dependencies before they are needed.

## Structure

- `frontend/`: Vite, React, and TypeScript. Use npm and retain `package-lock.json`.
- `backend/`: Python 3.12+, FastAPI, and uv. Use uv and retain `uv.lock`.
- The FastAPI app is `backend/src/backend/main.py` (`backend.main:app`).
- API routes use the `/api` prefix. Vite proxies this prefix to port 8000 in development.

## Commands

- Docker development: `docker compose up --build` (both services with live reload)
- After dependency changes: `docker compose up --build --renew-anon-volumes`
- Stop Docker development: `docker compose down --volumes`
- Frontend setup: `cd frontend && npm ci`
- Frontend development: `cd frontend && npm run dev`
- Frontend checks: `cd frontend && npm run lint && npm run build`
- Backend setup: `cd backend && uv sync`
- Backend development: `cd backend && uv run uvicorn backend.main:app --reload`
- Backend smoke check while running: `curl --fail http://localhost:8000/api/health`
- Add Python dependencies with `uv add` from `backend/`.

## Working conventions

- Use TypeScript for frontend code and type hints for Python code.
- Keep secrets in ignored `.env` files; document required variables in `.env.example`.
- Update the README when setup or commands change.
- Run relevant checks before reporting completion; state anything not verified.
- Add focused tests as application behavior grows.

## graphify

- **graphify** (`~/.Codex/skills/graphify/SKILL.md`) turns input into a knowledge graph.
- When the user types `/graphify`, invoke the Skill tool with `skill: "graphify"` before doing anything else.
