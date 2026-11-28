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

- Repository skills live in `.agents/skills/`; see `SKILLS.md` for their scope and sources. Read the relevant `SKILL.md` before using one.
- Use `ui-ux-pro-max` for UI/UX decisions, `frontend-design` for visual implementation, and `web-design-guidelines` for UI/accessibility reviews.
- Use `react-best-practices` for React performance; apply the React/Vite guidance relevant to this project.
- Use `fastapi` for API work and `playwright` for browser automation and UI verification. Project commands and stack choices take precedence over generic skill examples.

- Use TypeScript for frontend code and type hints for Python code.
- Keep secrets in ignored `.env` files; document required variables in `.env.example`.
- Update the README when setup or commands change.
- Run relevant checks before reporting completion; state anything not verified.
- Add focused tests as application behavior grows.

## Branches and commits

- Before starting a new feature, create a separate branch from the latest `develop`. Do not implement features directly on `develop` or `main`.
- Use descriptive branch names in the form `feature/<short-kebab-case-description>`, such as `feature/user-registration` or `feature/dashboard-filters`.
- Keep commits focused on one logical change. Write clear, descriptive commit messages that explain what changed; include why when it is not obvious.
- Use Conventional Commit messages such as `feat(auth): add user registration` or `fix(api): validate missing request fields`. Avoid vague messages such as `updates`, `changes`, or `fix stuff`.

## graphify

- **graphify** (`~/.Codex/skills/graphify/SKILL.md`) turns input into a knowledge graph.
- When the user types `/graphify`, invoke the Skill tool with `skill: "graphify"` before doing anything else.
