# Hackathon2026

Lecly is a study workspace with a React frontend, FastAPI backend, subject-scoped
knowledge retrieval, and an optional read-only connection to a local codebase.

> This is a hackathon prototype. Code and behavior change quickly, so keep
> documentation minimal and update the affected guidance when making changes.
> Link to code or generated docs instead of duplicating information they explain.

## Architecture

- `frontend/`: Vite, React, and TypeScript. The development server proxies `/api`
  to FastAPI; production hosting must route API requests separately.
- `backend/src/backend/`: API routes, PostgreSQL persistence, file ingestion,
  LLM integration, and background indexing/analysis workers.
- `backend/src/cli/`: the `remote-connect` program. It exposes bounded, read-only
  filesystem tools through an outbound WebSocket and the backend's MCP bridge.
- `backend/src/backend/cli/`: trusted database provisioning commands. These are
  separate from the local filesystem CLI, but share its Python project/tooling.

Chat history and project identities persist in PostgreSQL. Live MCP connections
require **one backend worker**. Restarting the CLI or backend reconnects the same
saved project; chat can continue without filesystem access while it is offline.
Teachers can manage subjects/materials and open analytics from the sidebar.
Students and teachers can chat within their own subjects. Chat pins are currently
kept in workspace memory and reset on reload.
Replies and grading feedback support Markdown. New messages appear immediately,
with a typing indicator and a short reply entrance animation; reduced motion is
respected. Subject links open a subject, and separate controls fold its chat list.
The sidebar keeps its slim scrollbar and the conversation keeps its own scrolling.

Selecting a different project starts a new conversation. Older disconnected chats
can be explicitly reconnected through the project selector, preserving messages.

Backend responsibilities follow the directory names: `api/` for HTTP handling,
`schemas/` for data contracts, `services/` for behavior, and `workers/` for jobs.
Edit model instructions in [prompts/](backend/src/backend/prompts/). Settings are
[grouped by domain](backend/src/backend/core/settings/) and loaded together by
[Settings](backend/src/backend/core/config.py); existing flat environment names apply.

### Database

PostgreSQL with pgvector 0.8+ stores users, sessions, subjects, chats, project
identities, document metadata, embeddings, and job state. Original files live in
ignored `backend/data/`, outside public routes. Back up the database and originals
together. Startup creates the schema; future incompatible changes need migrations.
The database role needs permission to install `vector` initially, or an administrator
must install it first.

Each subject maps to a unique knowledge collection. Collections organize materials;
they are not tenant permissions. Access checks belong to the account/subject APIs.
Background jobs survive restarts. Multiple ingestion processes must share the
originals directory; multi-host storage is outside this prototype.

For a local switch to `bge-m3` with 1024 dimensions, run
`bash scripts/rebuild-bge-m3-index.sh` from the repository root. It backs up the
database in `.local/backups/`, resets the derived index, and preserves accounts,
subjects, chats, and original files. The configured embedding service must be available.

### API

Use FastAPI's generated [API docs](http://localhost:8000/docs) for routes and schemas.
The [tutor contract](backend/docs/spec.md) describes browser authentication,
conversations, practice attempts, and teacher analytics.

Browser accounts use HttpOnly session cookies and CSRF protection. CLI device tokens
are separate from browser sessions. The knowledge API uses separate admin/read
service keys; never expose those keys in the frontend.

The tutor uses enrolled subjects, saved conversation history, and relevant teacher
materials. Practice first looks for complete exercises in retrieved teacher passages,
preserves their source, and avoids repeating an exercise in the same chat. It generates
new questions when no suitable exercise is retrieved; material-only requests stay strict. It chooses when to inspect an attached project. Raw tool results are not
saved in chat history, but saved answers may quote code. Relevant file contents are
sent to the configured LLM provider. Model calls, tool calls, time, and context are
bounded. There is no token-spending or monetary budget enforcement.

Conversation source selection is backend-supported through `source_document_ids`
when creating a chat and `GET/PATCH /api/chats/{chat_id}/sources`. `null` uses all
subject sources (the default); a list restricts retrieval and teacher exercises to
those sources; `[]` disables material retrieval. Only the chat owner may change it,
and every selected source must belong to the chat's subject. Deleted or unready
selected sources never widen the selection. Changes start a fresh LLM context while
preserving visible messages and completed results; exercises from the previous
context cannot accept new answers. Repeating the same selection preserves context.
Selection changes serialize with replies, practice, and grading. Restricted chats
instruct the model to stay within supplied evidence; this filters application data,
not the model's pretrained knowledge. Attached local projects remain independent.
Each message and practice request can override `source_document_ids` independently:
omit the field to inherit the conversation default, pass a list for selected sources,
`[]` for none, or `null` for all. Overrides never change the conversation default.
The effective selection is saved on messages and exercises, returned by their APIs,
and used for exercise feedback. Restricted questions receive only earlier messages
whose allowed sources fit within the current selection; other messages stay visible
in chat history. Retries keep the original effective sources, and reusing a request
ID with a different explicit selection returns a conflict.
Legacy completed responses remain replayable. Unfinished messages or exercises whose
original source selection was not recorded must be requested again as new questions.

## Contributing

Start features from the latest `develop` on `feature/<short-kebab-case-description>`.
Keep changes focused and preserve unrelated working changes. Prefer practical,
small improvements over abstractions or infrastructure without a current use.

### Tooling and setup

Install Docker/Compose, Node.js 22.12+ (24 recommended), npm, and
[uv](https://docs.astral.sh/uv/getting-started/installation/). Python is pinned to
3.12 in `backend/pyproject.toml`; install it with `uv python install 3.12` if needed.
Copy `backend/.env.example` to `backend/.env` and configure the providers below.

For containers, run `docker compose up --build` from the repository root and open
http://localhost:5173. Ports 5173, 8000, and 5432 must be available. Source changes
reload automatically. After dependency changes, rebuild with
`docker compose up --build --renew-anon-volumes`.
**`docker compose down --volumes` deletes the named database volume too**;
originals under `backend/data/` remain.

For local development, start the database with `docker compose up -d database`,
then use separate terminals for the backend and frontend:

| Service | Install dependencies | Start |
| --- | --- | --- |
| Backend | `make -C backend sync` | `make -C backend run` |
| Frontend | `npm --prefix frontend ci` | `npm --prefix frontend run dev` |

If port 5432 is occupied, start Compose with `DATABASE_PORT=15432` and update the
local `DATABASE_URL`. Vite's proxy is configured in
[vite.config.ts](frontend/vite.config.ts); containers override its backend target.
Use npm for frontend packages and `uv add` from `backend/` for Python dependencies.
Retain both lockfiles. Run `make -C backend help` for Python commands.

### Accounts and subjects

Registration creates a student. Teachers create/edit subjects, upload sources,
and share join codes;
students enter a code to enroll. A newly created subject displays its code once.
Teachers can extract HTML/text website sources in the editor, review the preview,
and submit the extracted text as a study source. Fetches reject private network
addresses, redirects, and oversized pages; pages requiring JavaScript are unsupported.
The backend supports teacher-managed topics and nested sub-topics for sources,
separate from AI analytics topics. Sources belong to at most one material topic;
existing sources start unassigned. Teachers can assign sources on upload, move them
in batches, clear assignments, or delete sources. Deleting a topic removes its
sub-topics and leaves their sources unassigned; moving sources preserves their index.
Duplicate uploads keep their existing assignment and can be moved explicitly.
See the generated API docs under `materials` for these operations and topic filters.
The additive topic schema update runs on backend startup and preserves existing data.
For demo accounts and an enrolled subject, set `SEED_TEACHER_PASSWORD` and
`SEED_STUDENT_PASSWORD` in your environment, then run from `backend/`:

```sh
uv run python -m backend.cli.seed examples/seed.json
```

| Demo role | Email | Password source |
| --- | --- | --- |
| Teacher | `teacher@university.example` | `SEED_TEACHER_PASSWORD` |
| Student | `student@university.example` | `SEED_STUDENT_PASSWORD` |

These accounts exist only after seeding. There are no default demo passwords.
Adapt [seed.json](backend/examples/seed.json) for other users/enrollments. Rerunning
it updates the specified accounts and revokes their browser sessions. The seeded
Calculus subject has no join code; create a subject in the UI to test joining by code.

### Remote codebase connection

With the backend running, connect an explicit project directory:

```sh
make -C backend connect DIR=/absolute/path/to/project
```

On first use, the CLI opens a browser link. Sign in with the account used for your
web chat, compare the displayed code, and approve. It saves a revocable 90-day token
in `~/.config/remote-connect/credentials.json` (or under `XDG_CONFIG_HOME`) with
owner-only permissions. Passwords are never saved. Set `REMOTE_CONNECT_WEB_URL` in
`backend/.env` if the website uses a different URL.

Projects are remembered by account, backend, and resolved directory. A saved project
name can replace the directory argument. `make -C backend projects` lists them;
`make -C backend logout` revokes this backend's saved CLI sign-in while keeping
project identities. Website logout does not log out the CLI. Keep the CLI running;
it retries temporary disconnections automatically. Select its project in the chat.

The printed MCP URL also supports external clients using a bearer token for the same
user. `REMOTE_CONNECT_TOKEN` can supply an existing device or browser-session token.
Mock tokens and knowledge-service keys are not accepted. No local listening port is
needed. All files within the selected root are in scope; symlinks are blocked and
reads/searches are bounded. The CLI supports macOS and Linux. File watching and
change notifications are deferred.

### Configuration

Required variables and examples live in [backend/.env.example](backend/.env.example).
Keep secrets in ignored `.env` files. Configure `LLM_BASE_URL`, `LLM_API_KEY`, and
`LLM_MODEL` for the tutor; project chat additionally requires native function calling.
`TUTOR_PERSONA` selects the encouraging or sarcastic tutor style. Configure the
optional `VISION_*` provider to transcribe uploaded images. Embedding configuration
is independent. Document text and search queries go to the
embedding provider; unavailable providers produce errors rather than fake results.
Changing embedding identity/dimensions or chunk settings requires re-ingestion in a
new database. Configure `ALLOWED_ORIGINS` for the website and enable secure cookies
when deploying over HTTPS.

Knowledge service keys must be different random values of at least 32 characters.
Generate each with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`
from `backend/`. Compose overrides the database hostname and storage path for containers.
See [compose.yaml](compose.yaml) for container configuration.

### Conventions

- Use TypeScript for frontend code and type hints for Python.
- Keep behavior in focused modules and data contracts in schemas/types.
- Use descriptive Conventional Commits, such as `feat(auth): add registration`
  or `fix(chat): preserve retry IDs`. Explain non-obvious decisions.

### Validation and code quality

From the repository root:

```sh
make -C backend check
TEST_DATABASE_URL=postgresql://knowledge:knowledge@localhost:5432/knowledge make -C backend test
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build
```

Backend tests skip database cases without `TEST_DATABASE_URL`. Database tests create
isolated schemas and remove them afterward; the role needs schema creation/deletion
permission. Providers are mocked, so automated checks do not make paid LLM or
embedding calls. Real model quality and browser flows need separate checks.
Frontend HTTP regressions use Node's built-in test runner without extra dependencies.

`make check` runs Ruff lint and ty, without formatting. Formatting is manual;
`make -C backend fix` applies lint fixes **and** formatting. Build the Python package
with `make -C backend package` when changing packaging/module layout. Check a running
backend at http://localhost:8000/api/health. State what remains unverified.

### Documentation

Keep project/developer documentation in this README and agent-specific instructions
in `AGENTS.md`. Document setup, decisions, and constraints that are not obvious from
code. Link to generated API docs, source, and configuration examples instead of
copying endpoint lists, schemas, defaults, or dependencies. Remove stale/redundant
details when changing behavior; ask if unsure what belongs in the documentation.
Repository-local agent skills live in `.agents/skills/`.

## References

- [Frontend scripts and dependencies](frontend/package.json)
- [Backend dependencies and packaging](backend/pyproject.toml)
- [Database schema](backend/src/backend/db/schema.sql)
- [Knowledge retrieval service](backend/src/backend/services/knowledge.py)
- [FastAPI](https://fastapi.tiangolo.com/)
- [pgvector](https://github.com/pgvector/pgvector)

## Glossary

- **Project**: a saved local directory identity, reused across CLI restarts.
- **Connection**: the live WebSocket/MCP session providing access to that project.
- **Device token**: a revocable CLI credential, independent of browser login.
- **Development proxy**: Vite forwarding frontend `/api` requests to FastAPI.
