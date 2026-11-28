# Hackathon2026

Minimal hackathon skeleton with a Vite + React + TypeScript frontend and a
uv-managed FastAPI backend.

## Development with Docker

With Docker and Docker Compose installed, run from the repository root:

```sh
docker compose up --build
```

- Frontend: http://localhost:5173
- Backend API docs: http://localhost:8000/docs
- Health check through the frontend proxy: http://localhost:5173/api/health

Source files are mounted into both containers. React changes hot-reload and
Python changes restart FastAPI automatically. Dependencies stay in containers.
Stop any local servers using ports 5173 or 8000 before starting Compose.

After changing dependencies or lockfiles, rebuild and refresh the frontend's
anonymous dependency volume:

```sh
docker compose up --build --renew-anon-volumes
```

Stop and remove the development containers and anonymous volumes:

```sh
docker compose down --volumes
```

## Local development requirements

- Node.js 22.12+ (Node.js 24 recommended) and npm
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Python 3.12 (`uv python install 3.12`)

## Development

Run the backend in one terminal:

```sh
cd backend
uv sync
uv run uvicorn backend.main:app --reload
```

API: http://localhost:8000 · Swagger docs: http://localhost:8000/docs

Run the frontend in another terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite (normally http://localhost:5173).
During development, Vite proxies `/api` requests to http://127.0.0.1:8000.
The health endpoint is `GET /api/health`, returning `{"status":"ok"}`.

## Checks

```sh
cd frontend
npm run lint
npm run build
```

With the backend running, smoke-test it with:

```sh
curl --fail http://localhost:8000/api/health
```

The production frontend is written to `frontend/dist/`. The development proxy
does not apply to production; configure your hosting to route `/api` to FastAPI.

## Layout

- `.agents/skills/`: repository-local agent skills; see [SKILLS.md](SKILLS.md) for usage and sources
- `frontend/`: React application, managed with npm
- `backend/src/backend/`: FastAPI application, managed with uv
- `AGENTS.md`: guidance for coding agents working in this repository
