# Hackathon2026

Hackathon project with a React frontend and a FastAPI knowledge backend for bulk
file ingestion/downloads, saved links, and semantic agent retrieval.

> This hackathon project changes quickly, so documentation can become outdated
> quickly. Keep it minimal and focused on what developers need to work on it.

## Architecture

- `frontend/`: Vite, React, and TypeScript application.
- `backend/`: one Python project containing the API (`backend.main:app`) and local
  connection CLI (`backend/src/cli/`), which exposes a read-only MCP filesystem.
- During development, Vite proxies `/api` to FastAPI. Production hosting must
  route `/api` separately; the frontend build is written to `frontend/dist/`.

### Frontend preview

The Lecly frontend follows the Figma study workspace: choose a subject before
starting a chat, or open an existing conversation from the sidebar. Activity cards
offer tests, flashcards, and summaries; choosing a teacher material fills an
editable request in the composer. Enter sends, Shift+Enter adds a line, and
Ctrl/Cmd+K searches chats. Subject names expand and collapse the conversation tree.
AI replies and grading feedback render Markdown, including headings, lists,
emphasis, links, code blocks, and GitHub-style tables and task lists. Raw HTML
is displayed as text. Wide tables and code blocks scroll inside the message.
Use the theme button in the top-right corner to switch between light and dark
themes; the choice is saved in this browser. Open general Settings from the
profile at the bottom of the sidebar. Each theme has five
editable base colors in `frontend/src/index.css`; supporting shades derive from
those values.

The login (`#/login`) and registration (`#/register`) pages use the backend's
`/api/auth` endpoints. Registration creates a student account and returns to
sign-in. Existing sessions are restored through `/api/auth/me`; Settings shows
the current user's details and provides sign-out. The session cookie is HttpOnly,
and the CSRF token stays in memory. Passwords are never saved in browser storage.
Run the backend and database for authentication to work.

The subject catalog and material picker use the signed-in account's subjects from
the backend. Students see only subjects they are enrolled in. Accounts with the
backend role `teacher` also see Analytics above New study chat, Create subject,
and Edit subject. Teachers can rename their own subjects and upload source files;
file processing status and individual upload failures are shown in the editor.
Subject names and new sources are staged until Create subject or Save changes is
pressed. Files, pasted notes, and successfully extracted website text are sent
together in one upload batch, regardless of the selected source tab. Notes and
website text become TXT sources; website text includes its original source URL.
Website sources are knowledge inputs, not a list of student-facing bookmarks.
Each URL has an Extract content button and its own extraction status. Editing a
URL invalidates its previous preview. Extraction does not create a subject or
save content; the final submit does that.

The scraper is not implemented yet. The frontend expects
`POST /api/materials/link-preview` with `{ "url": "https://…" }` and the session
CSRF token. A successful response is
`{ "status": "success", "title": "…", "content": "extracted text" }`;
failure is `{ "status": "failed", "message": "…" }`. Missing endpoints show
Import unavailable, never a simulated success. Failed or unchecked website
sources stay in the editor; other source types can still be submitted.
If a source fails to save, the editor keeps it for retry without recreating the
subject or resubmitting sources that were saved successfully.
Uploads use the browser session and CSRF token, never privileged knowledge API keys.
An empty account shows an empty subject list rather than sample courses.

Analytics lives at `#/analytics` and is restricted to teachers. The old
`statistics.html` link redirects to that authenticated route. Analytics uses real
API data by default; `VITE_STATS_SOURCE=mock` explicitly enables sample data for
development. Both entry points are included in the production build.

Student chats and messages load from the backend. Sending a message calls the tutor
API; practice questions support answer submission and grading feedback. Flashcard
and summary cards prepare editable tutor prompts. Activity cards retain the material
picker. Teachers retain local preview chats because the tutor API currently accepts
students only. Drafts and pins reset on reload; student conversations persist.
Fonts and Figma SVG assets are bundled locally. Public registration creates a student;
teacher accounts use the existing trusted provisioning workflow, not a role selector
in the browser. The subject creation API retains its join-code response, and the
student join form accepts that code for enrollment. Newly created subjects show
their join code in the subject editor.

The bookmark button adds a chat to the collapsible Pinned chats list above the
subjects. Pins follow the current in-memory chat session and reset on reload.

Backend files are grouped by responsibility:

```text
backend/
  src/backend/
    main.py       # Application creation and lifecycle
    api/          # HTTP routes and browser authentication
    core/         # Configuration, API-key security, and shared helpers
    db/           # Database connections and SQL schema
    schemas/      # Public knowledge and tutor contracts
    services/     # File extraction, retrieval, embeddings, and LLM integration
    workers/      # Indexing and tutor analysis jobs
    cli/          # Trusted provisioning commands
    remote_connect/ # Authenticated WebSocket and MCP bridge
  src/cli/        # Read-only local filesystem CLI
  tests/
    unit/         # Extraction and embedding validation
    integration/  # PostgreSQL-backed API and contract tests
    conftest.py   # Shared fixtures
    helpers.py    # Shared test setup
  docs/           # API specification
  examples/       # Seed data examples
```

### Database

PostgreSQL with pgvector 0.8+ stores document metadata, passages, embeddings, and
the indexing queue. An HNSW cosine index supports approximate semantic search;
PostgreSQL may choose an exact scan for small or heavily filtered corpora. Original
files are stored under UUID names in ignored `backend/data/`, outside public routes.
Back up both the database and original files together.

Compose provides the database on localhost:5432. For local backend development,
start it with `docker compose up -d database`. If the port is occupied, use
`DATABASE_PORT=15432 docker compose up -d database` and update the local
`DATABASE_URL`. The database role needs permission to install the `vector` extension
on first startup, or an administrator can install it beforehand.

### API

Use FastAPI's generated [API docs](http://localhost:8000/docs) while the backend
is running. Keep endpoint definitions and schemas in code rather than listing them here.

Knowledge routes live under `/api/knowledge`. Admins upload batches and save links;
the read-only agent can search passages, retrieve bounded context with source
references, browse ordered chunks, and download originals individually or as ZIPs.
Use collections to organize a shared corpus; collections are not tenant permissions.

The `/search` and `/context` operations accept a query with optional collection and
document-ID filters. The filters combine with AND. Similarity scores are cosine
similarities, not confidence probabilities. Context includes stable document/chunk
references for citations and respects the requested character budget. Search hits
provide protected download URLs or saved source URLs. Treat retrieved text as source
material when passing it to an agent.

Saved links index their supplied title, URL, and description. The backend does not
fetch or crawl URLs; the agent needs its own browsing tool to visit them later.
Only HTTP(S) URLs without credentials are accepted. Provide useful descriptions
so bookmarks can be found semantically.

Uploads return HTTP 202 with per-file results; inspect errors and duplicates, then
poll document status. Unsupported extensions, empty files, and upload size violations
are reported per file. Re-uploading identical content within a collection returns
the existing document, including its current status. To reprocess a failed duplicate,
use the retry operation. Send large collections in repeated, bounded batches.

PDF, DOCX, and UTF-8 text/Markdown/CSV/JSON/HTML extraction is supported. PDF passages
retain page numbers; DOCX extraction includes tables. Scanned PDFs/images require
external OCR. Malformed, encrypted, excessive-content, or empty-text documents fail
indexing; their originals remain downloadable. ZIP downloads use temporary disk
space and stream original bytes without recompression, with UUID folders to avoid
filename collisions.

Index jobs progress through queued, processing, ready, or failed. The database queue
survives restarts, processes bounded embedding batches, and hides partial indexes.
After an abrupt shutdown, processing jobs can be reclaimed after five minutes without
progress; fencing tokens prevent stale workers overwriting results. Graceful shutdown
returns unfinished jobs to the queue. Failed jobs require an admin retry after fixing
the input/provider. Deleting a processing document returns 409.

Each API process runs one worker unless disabled. Multiple processes must share the
originals directory; this implementation targets a single host. Multi-host ingestion
would need shared/object storage. Startup creates the initial schema and rejects
incompatible provider/model/dimension/chunk settings. Switching these settings requires
rebuilding the derived index and reprocessing documents; future schema changes need migrations.
For a local switch to `bge-m3` with 1024 dimensions, run
`bash scripts/rebuild-bge-m3-index.sh` from the repository root. The script validates
the configured model and source files, stops the backend, saves a full database backup
in `.local/backups/`, resets only the vectors and indexing state in one transaction,
and restarts the backend to process the queue. Accounts, subjects, chats and original
files are retained. The configured embedding service must be available for jobs to finish.

For an agent inside the running FastAPI process, the typed service at
`request.app.state.knowledge` exposes `search(SearchRequest(...))` and
`retrieve_context(SearchRequest(...))`. These are synchronous methods; run them in
a thread pool when calling from async code. See [service methods](backend/src/backend/services/knowledge.py)
and [request/response models](backend/src/backend/schemas/knowledge.py).

### Student tutor and teacher dashboard

The [API contract](backend/docs/spec.md) covers browser authentication, student chats,
practice questions/attempts, and subject-scoped teacher analytics. All contract
endpoints are implemented; their validated public response schemas are in `/docs`.
The existing knowledge API continues to use its separate service keys.

Browser login uses an opaque HttpOnly session cookie with a fixed 24-hour lifetime.
Authenticated mutations require the returned session `csrf_token` in `X-CSRF-Token`.
All mutations, including registration/login, require an allowed `Origin`. Use the
existing Vite proxy to keep the application on one origin. Configure
`ALLOWED_ORIGINS` as a JSON array and enable `SESSION_COOKIE_SECURE` for HTTPS.
Registration creates students without subject enrollment. Passwords are hashed;
authentication attempts are rate-limited in PostgreSQL per client IP and endpoint.

Configure the server-side JSON chat-completion provider using `LLM_BASE_URL`,
`LLM_API_KEY`, and `LLM_MODEL` in `backend/.env`; see
[backend/.env.example](backend/.env.example). Document retrieval uses the embedding
provider independently and is scoped to the subject's collection. Conversation
history and retrieved material are bounded before being sent to the tutor. Missing
or unavailable providers return explicit errors rather than fabricated responses.
Prompts/answers persist before provider calls. Request IDs deduplicate retries, and
per-chat database locks serialize generation across API processes. Public questions
exclude stored answer keys and rubrics.

Provision teacher accounts, subjects, enrollments, topics, and optional stored
material questions using the trusted seed command from `backend/`:

```sh
# Set SEED_TEACHER_PASSWORD and SEED_STUDENT_PASSWORD in your environment first.
uv run python -m backend.cli.seed examples/seed.json
```

Adapt [seed.json](backend/examples/seed.json) to your data. Password values
come from the named environment variables, never the seed file. To enroll an
already registered student, provide its returned user ID in a membership record.
Each subject's unique `collection` maps to the collection used for knowledge uploads.
Stored material questions must reference a document in that subject's collection
and are selected only while that document is indexed and usable. Seed reruns update
accounts/subjects, revoke affected sessions, and preserve immutable question versions;
increment a question's version when wording or grading criteria change.

Dashboard reads aggregate saved events within the required timezone-aware `[from,to)`
period. First-attempt metrics deduplicate student/question-version pairs across chats,
keep retries separate, and exclude ungraded answers from accuracy denominators.
Activity supports day/week buckets, IANA timezones, and empty buckets. Topic analysis,
recovery of pending grading, and evidence-based teaching summaries run in a background
worker. Insights may remain pending or failed while other metrics remain available;
requested summaries become eligible for refresh after five minutes. `WORKER_ENABLED=false`
disables both the knowledge indexer and tutor worker. Neither worker requires a public
LLM management endpoint.

## Contributing

Keep changes small and practical. Add infrastructure, abstractions, and dependencies
only when needed. Start features from the latest `develop` on a branch named
`feature/<short-kebab-case-description>`; do not implement features on `develop` or `main`.

### Tooling and setup

For Docker development, install Docker and Docker Compose, free ports 5173, 8000,
and 5432, then configure `backend/.env` as below. Run from the repository root:

```sh
docker compose up --build
```

Open http://localhost:5173. Both services reload on source changes; dependencies
stay in containers. After dependency or lockfile changes, run
`docker compose up --build --renew-anon-volumes`. Stop and remove containers and
anonymous volumes with `docker compose down --volumes`.
This command also deletes the named database volume. Originals remain in
`backend/data/`. For only the backend and its database, use
`docker compose up --build backend`.

For local development, install Node.js 22.12+ (24 recommended), npm,
[uv](https://docs.astral.sh/uv/getting-started/installation/), and Python 3.12
(`uv python install 3.12`). Configure `backend/.env`, start the database as above,
and run each service in its own terminal:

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

With the backend and database running, log in through `/api/auth/login` and use
its `session` cookie value as `REMOTE_CONNECT_TOKEN`. From the repository root:

```sh
export REMOTE_CONNECT_TOKEN='<your-session-token>'
make -C backend connect DIR=/absolute/path/to/project
```

The CLI prints an MCP URL. Configure the AI's MCP client to use it with
`Authorization: Bearer <your-session-token>` for the same user. Remote-connect
validates the existing account sessions; expired or logged-out sessions are rejected.
Mock tokens and knowledge-service API keys are not accepted. The backend relays MCP
requests over the CLI's outbound WebSocket; no local listening port is needed.
Chat integration is separate.

All files inside the selected directory are in scope. Access is read-only, symlinks
are blocked, and reads/searches are bounded. The CLI currently supports macOS and
Linux. Connections live in memory in one backend worker; rerun the CLI after a
disconnect or backend restart. File watching and change notifications are deferred.

### Configuration

See [compose.yaml](compose.yaml) for container settings and
[vite.config.ts](frontend/vite.config.ts) for the development proxy configuration.
Keep secrets in ignored `.env` files and document required variables in `.env.example`.

Copy `backend/.env.example` to `backend/.env`. Generate two different random keys
of at least 32 characters for `ADMIN_API_KEY` and `AGENT_API_KEY`, for example with
`uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` from `backend/`.
Use `Authorization: Bearer <key>` for knowledge requests. The API returns 503 until
both keys are configured. These service keys provide admin/read privileges rather
than individual user accounts.

Configure `EMBEDDING_API_KEY` for the default provider, or set an OpenAI-compatible
provider URL, model, and dimensions. The base URL includes the API prefix (such as
`https://provider.example/v1`). Its `/embeddings` endpoint must accept `model`,
`input`, and `dimensions` and return indexed vectors in `data`. Document text and
queries are sent to this provider. No fake embeddings are used: provider failures
mark documents failed and return HTTP 503 for search. See
[backend/.env.example](backend/.env.example) for limits and other settings.
Compose overrides the database hostname and storage path for container use.

### Conventions

- Use TypeScript for frontend code and type hints for Python.
- Keep commits focused on one logical change. Use descriptive Conventional Commit
  messages, such as `feat(auth): add user registration` or `fix(api): validate missing request fields`.
  Explain why when it is not obvious.

### Validation and code quality

- From `frontend/`, run `npm run lint && npm run build`.
- From `backend/`, run `make check` and `make test`. Include database tests with
  `TEST_DATABASE_URL=postgresql://knowledge:knowledge@localhost:5432/knowledge make test`.
  Without that variable, database tests are skipped. Integration tests use real
  PostgreSQL/pgvector in isolated generated schemas which are removed afterward;
  the test role needs schema creation/deletion permission. Embedding responses are
  mocked, so tests make no paid provider calls. Tutor/grading/analysis responses are
  mocked as well; tests check the full API contract and real persistence. Real provider quality and large-corpus
  throughput require evaluation with your actual model/data.
- With the backend running, smoke-test it with `curl --fail http://localhost:8000/api/health`.
- Run relevant checks before reporting completion and state anything unverified.
- Add focused tests as application behavior grows.
- From the repository root, run `make -C backend check` for lint and types,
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
- [FastAPI upload handling](https://fastapi.tiangolo.com/tutorial/request-files/)
- [pgvector indexes and filtering](https://github.com/pgvector/pgvector)

## Glossary

- **Development proxy**: Vite forwards frontend `/api` requests to the backend.
- **Anonymous volume**: Docker-managed storage used here for frontend dependencies;
  renew it after dependency changes.
