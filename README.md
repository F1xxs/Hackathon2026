# Hackathon2026

Minimal hackathon skeleton with a React frontend and FastAPI backend.

> This hackathon project changes quickly, so documentation can become outdated
> quickly. Keep it minimal and focused on what developers need to work on it.

## Architecture

- `frontend/`: Vite, React, and TypeScript application.
- `backend/`: one Python project containing the API (`backend.main:app`) and local
  connection CLI (`backend/src/cli/`), which exposes a read-only MCP filesystem.
- During development, Vite proxies `/api` to FastAPI. Production hosting must
  route `/api` separately; the frontend build is written to `frontend/dist/`.

### Database

No database is configured yet.

### API

Use FastAPI's generated [API docs](http://localhost:8000/docs) while the backend
is running. Keep endpoint definitions and schemas in code rather than listing them here.

## Contributing

Keep changes small and practical. Add infrastructure, abstractions, and dependencies
only when needed. Start features from the latest `develop` on a branch named
`feature/<short-kebab-case-description>`; do not implement features on `develop` or `main`.

### Tooling and setup

For Docker development, install Docker and Docker Compose, free ports 5173 and 8000,
then run from the repository root:

```sh
docker compose up --build
```

Open http://localhost:5173. Both services reload on source changes; dependencies
stay in containers. After dependency or lockfile changes, run
`docker compose up --build --renew-anon-volumes`. Stop and remove containers and
anonymous volumes with `docker compose down --volumes`.

For local development, install Node.js 22.12+ (24 recommended), npm,
[uv](https://docs.astral.sh/uv/getting-started/installation/), and Python 3.12
(`uv python install 3.12`). Run each service in its own terminal:

| Directory | Setup | Start |
| --- | --- | --- |
| `backend/` | `make sync` | `make run` |
| `frontend/` | `npm ci` | `npm run dev` |

Use npm for frontend dependencies and uv for backend dependencies (`uv add` from
`backend/`). Retain `package-lock.json` and `uv.lock`. Repository-local agent skills
live in `.agents/skills/`.

Run `make -C backend help` for Python development commands. Ruff and ty are included
as development dependencies; `make -C backend fix` applies lint fixes and formatting.

### Remote codebase connection

With the backend running, run from the repository root:

```sh
REMOTE_CONNECT_TOKEN=dev-token uv run --project backend remote-connect /path/to/project
```

The CLI prints an MCP URL. Configure the AI's MCP client to use it with
`Authorization: Bearer dev-token`. The backend relays MCP requests over the CLI's
outbound WebSocket; no local listening port is needed. Chat integration is separate.
Authentication is currently mocked in
[mock_auth.py](backend/src/backend/remote_connect/mock_auth.py); replace it with
shared authentication when available.

All files inside the selected directory are in scope. Access is read-only, symlinks
are blocked, and reads/searches are bounded. The CLI currently supports macOS and
Linux. Connections live in memory in one backend worker; rerun the CLI after a
disconnect or backend restart. File watching and change notifications are deferred.

### Configuration

See [compose.yaml](compose.yaml) for container settings and
[vite.config.ts](frontend/vite.config.ts) for the development proxy configuration.
Keep secrets in ignored `.env` files and document required variables in `.env.example`.

### Conventions

- Use TypeScript for frontend code and type hints for Python.
- Keep commits focused on one logical change. Use descriptive Conventional Commit
  messages, such as `feat(auth): add user registration` or `fix(api): validate missing request fields`.
  Explain why when it is not obvious.

### Validation and code quality

- From `frontend/`, run `npm run lint && npm run build`.
- With the backend running, smoke-test it with `curl --fail http://localhost:8000/api/health`.
- Run relevant checks before reporting completion and state anything unverified.
- Add focused tests as application behavior grows.
- From the repository root, run `make -C backend check` for lint, types, and formatting,
  and `make -C backend test` for Python unit and integration tests.

### Documentation

- Keep project documentation in this README; keep `AGENTS.md` for agent-specific instructions.
- Update affected documentation when setup, commands, or developer guidance changes.
- Document decisions, constraints, and setup that are not obvious from code.
- Link to source or generated documentation instead of duplicating easily derived
  details, including API endpoints, schemas, dependency lists, and configuration defaults.
- Remove stale or redundant details as the project changes. If unsure whether
  something belongs in the docs or should be removed, ask first.

## References

- [Frontend scripts and dependencies](frontend/package.json)
- [Backend dependencies and packaging](backend/pyproject.toml)

## Glossary

- **Development proxy**: Vite forwards frontend `/api` requests to the backend.
- **Anonymous volume**: Docker-managed storage used here for frontend dependencies;
  renew it after dependency changes.
