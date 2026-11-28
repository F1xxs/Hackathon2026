# Hackathon2026

Hackathon project with a React frontend and a FastAPI knowledge backend for bulk
file ingestion/downloads, saved links, and semantic agent retrieval.

> This hackathon project changes quickly, so documentation can become outdated
> quickly. Keep it minimal and focused on what developers need to work on it.

## Architecture

- `frontend/`: Vite, React, and TypeScript application.
- `backend/`: Python API, starting at `backend/src/backend/main.py` (`backend.main:app`).
- During development, Vite proxies `/api` to FastAPI. Production hosting must
  route `/api` separately; the frontend build is written to `frontend/dist/`.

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
All new material must specify a subject. Collections remain the internal subject mapping, and sections organize material within each subject.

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

PDF, DOCX, PPTX, PNG/JPEG/WebP, and UTF-8 text/Markdown/CSV/JSON/HTML are supported.
PDF pages retain page numbers, PowerPoint slides retain slide numbers, and scanned
pages/images use the configured vision provider. Source text and AI descriptions
remain separate; DOCX extraction includes tables. Malformed, encrypted, excessive-content, or empty-text documents fail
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
a new database and re-ingestion. Versioned, transactional SQL migrations now apply automatically at startup; back up PostgreSQL and the file directories before deployment.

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

Teachers can upload files and check indexing status for subjects they manage using
their browser session and CSRF token. The server selects the subject's collection;
no admin API key is needed. These uploads use the same limits, deduplication, and
indexing pipeline as admin uploads, and become available to the subject's tutor
once indexed. See the [teacher materials contract](backend/docs/spec.md#teacher-course-materials).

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


### Visual ingestion and organization

Material belongs to **Subject → Section → Material**. Sections are flat lecture,
week, or part entries with optional numbers and independent ordering; Unassigned
means no section. Teachers create/rename/reorder sections, assign a section on
single or batch upload, move material later, and save links with descriptions.
Deleting a section retains its material under Unassigned. Moves change live search
metadata without re-analysis or re-embedding. Duplicate files/links keep their
existing section and return `section_conflict` when the requested section differs.
The teacher client displays this conflict instead of moving existing content.

The frontend now provides a teacher course-library workspace. A subject must be
chosen explicitly. Selections are split by server-provided byte/count limits, with
multipart overhead reserved. Per-file uploading, queued, processing, ready, failed,
and rejection messages are shown; polling resumes after reload. Links remain
bookmarks only: no website contents are fetched. Teacher section/material APIs and
session-scoped search are documented in `/docs` and [the contract](backend/docs/spec.md).
Admin upload/link calls now also require an explicit `subject_id`; a supplied legacy
collection must match that subject.

Set `VISION_BASE_URL`, `VISION_API_KEY`, and `VISION_MODEL` in `backend/.env` to an
image-input-capable JSON chat-completion provider. The service runs an actual image
input capability probe before the first visual analysis. Rejected image input or a
failed probe produces a configuration error on the material. The integration tests
mock the provider and do **not** establish real-model OCR/vision quality. For visual
tutor questions, relevant rendered images are sent using this vision model, bounded
by `TUTOR_MAX_IMAGES`; ordinary text-only tutor calls use `LLM_MODEL`.

Images are validated and normalized into private JPEG previews. PDF pages with
little usable text, raster images, or vector drawings receive vision analysis;
mixed PDFs retain native text on other pages. Every PowerPoint slide is rendered
and analyzed to retain layout and diagrams, with native text/tables and embedded
images extracted separately. Speaker notes stay in teacher-only analysis records,
never in student vectors, tutor inputs, or student analysis responses. Original PPTX
files are teacher/admin-only because they contain those notes; students receive
permission-checked rendered slides instead. AI visual descriptions and uncertainty
are explicitly labeled as interpretation, separate from source transcription.

Each visual unit has a PostgreSQL record including material ID, page/slide number,
source text, transcription, description, uncertainty, status/error, model, and
analysis version. Successful unit analysis is cached across retries; a model or
`ANALYSIS_VERSION` change invalidates that cache. Failed document indexes remain
excluded from search. Job leases, fencing, batch persistence, and queued cleanup
survive restarts. AI calls have bounded retries/backoff; processing uses one index
worker per API process, with a configured per-process vision semaphore. Run one API
process to keep the default deployment's global ingestion concurrency at one.
Vision requests log token/image usage to `ai_usage`; provider calls also emit
`ai_usage` log events without prompts, document contents, or credentials.

**Conversion setup:** slides use the stable LibreOfficeKit C interface in the isolated
process, avoiding the desktop launcher’s global IPC socket. The backend Docker image installs LibreOffice Impress,
fonts, `util-linux`, and `libseccomp2`. Native Linux deployments need those packages
and Linux Landlock ABI 3+ (kernel 6.2+ recommended). Conversion runs with a minimal
environment, Landlock filesystem restrictions, seccomp network/privileged-syscall
restrictions, and CPU/memory/file-output/wall-time limits. No Docker privilege or
unconfined security profile is needed. Conversion fails closed if sandbox support
is missing. Macros, encrypted/unsafe archives, external document resources,
unsupported image formats/animations, oversized rasters, and path traversal are
rejected. PDFs/images are processed under the same sandbox as presentations.
Fonts can change presentation fidelity; inspect representative slides after setup.

Configure limits in [backend/.env.example](backend/.env.example), including maximum
slides/pages, input image pixels/dimensions, preview resolution, extracted text,
derived storage, conversion resources, retries, and images per tutor request.
Originals remain in `backend/data/files/`; derived previews are in
`backend/data/derived/`. **Back up PostgreSQL and the entire `backend/data/` tree
together**, with writers paused for a consistent snapshot. Restore both before
starting workers. A pending cleanup record handles deletion failures; orphan cleanup
runs automatically on worker startup and hourly, with an hour-long grace period to
avoid touching active saves. It reconciles uncertain database commits before removing files.

Recovery commands, run from `backend/` with the configured database:

```sh
# Regenerate derived previews from an original without calling AI or changing vectors:
uv run python -m backend.cli.materials regenerate MATERIAL_UUID
# Retry interrupted deletions and clean old orphaned original/derived files:
uv run python -m backend.cli.materials cleanup
# Explicitly assign an unmapped legacy material (never guess its subject):
uv run python -m backend.cli.materials assign-subject MATERIAL_UUID SUBJECT_ID
```

Migrations preserve existing originals, passages, vectors, conversations and accounts.
Existing material with an established subject/collection mapping starts Unassigned;
unmapped legacy records are quarantined until explicitly assigned using the command
above. Uniqueness conflicts during assignment are rejected, not silently merged.
See [the reproducible load-test result](backend/docs/load-test-result.json) for the
mocked 300-file, 60-batch run, including its rendering/provider limitations.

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
| `backend/` | `uv sync` | `uv run uvicorn backend.main:app --reload` |
| `frontend/` | `npm ci` | `npm run dev` |

Use npm for frontend dependencies and uv for backend dependencies (`uv add` from
`backend/`). Retain `package-lock.json` and `uv.lock`. Repository-local agent skills
live in `.agents/skills/`.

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
- From `backend/`, run `uv run ruff check .`, `uv run ruff format --check .`, and
  `uv run pytest`. Include database tests with
  `TEST_DATABASE_URL=postgresql://knowledge:knowledge@localhost:5432/knowledge uv run pytest`.
  Without that variable, database tests are skipped. Integration tests use real
  PostgreSQL/pgvector in isolated generated schemas which are removed afterward;
  the test role needs schema creation/deletion permission. Embedding responses are
  mocked, so tests make no paid provider calls. Tutor/grading/analysis responses are
  mocked as well; tests check the full API contract and real persistence. Real provider quality and large-corpus
  throughput require evaluation with your actual model/data.
- Run the real sandboxed converter checks with system dependencies installed:
  `docker compose run --rm --no-deps backend pytest -q tests/unit/test_real_conversion.py`.
  These generated image/mixed-PDF/PowerPoint fixtures make no AI calls and check that
  speaker notes are absent from the rendered presentation. The native suite skips
  the PowerPoint smoke check when LibreOffice is absent.
- From `frontend/`, test automatic upload batching using Node 24:
  `node --experimental-strip-types tests/batches.test.ts`.
- With the backend running, smoke-test it with `curl --fail http://localhost:8000/api/health`.
- Run relevant checks before reporting completion and state anything unverified.
- Add focused tests as application behavior grows.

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
