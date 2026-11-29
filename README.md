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
- `backend/src/backend/seeder/`: trusted demo-data provisioning and material
  indexing. It is separate from the local filesystem CLI but shares its Python
  project/tooling.

Chat history and project identities persist in PostgreSQL. Live MCP connections
require **one backend worker**. Restarting the CLI or backend reconnects the same
saved project; chat can continue without filesystem access while it is offline.
Teachers can manage subjects/materials and open analytics from the sidebar.
In the subject editor, **Delete subject** lets the owning teacher permanently remove
the subject for everyone after a warning dialog. This removes enrollments, all chats
(including retained deleted chats), practice data, statistics, sources, embeddings and
uploaded originals. Accounts, connected projects and other subjects are kept. Busy chats
or uploads must finish before deletion; failed original-file cleanup is retried by the
index worker and on backend startup.
Each saved source in the subject editor includes its own expandable correctness
review, covering existing and new indexed teacher files, pasted notes, and imported
website snapshots. Each source gets
passage analysis and quoted findings ranked from insignificant typos through minor,
moderate, serious, and critical educational errors, with suggested corrections and
uncertainty labels. Each finding previews the exact replacement; **Apply correction**
saves it to the source's extracted study text, replaces every matching occurrence,
reindexes it for students, and starts a fresh review. Uploaded originals and their
layout stay unchanged. Stale or repeated correction requests are rejected.
Reviews use the configured LLM (or a separate review model), resume from saved passage progress,
and can be retried after failure. Progress shows the number of reviewed passages;
provider timeouts and configuration failures include actionable feedback. Findings
that cannot be matched to the source are excluded with a passage verification warning. See
[review time limits](backend/docs/environment.md#retrieval-and-llm). They cover extracted text (including available image
descriptions), not independently verified references or guaranteed correctness; bookmark
metadata alone is not reviewed. Background workers must be enabled.
The subject editor can delete ready or failed sources using ×. Refresh reloads processing
statuses; it does not retry a failed indexing job.
Students and teachers can chat within their own subjects and delete their chats
from the sidebar. Deleted chats become inaccessible, while their questions and practice
results remain stored for teacher analytics. Teachers can use **Manage saved statistics**
in Analytics to exclude evidence before a chosen date, including later answers to tests
presented before that date. This clears cached summaries and keeps student chats available;
it does not erase the underlying records. Both actions require confirmation in a styled dialog. Chat pins are currently
kept in workspace memory and reset on reload.
Twenty consecutive theme-button activations unlock Yoda's voice for tutor replies in
the current page, including project chats. Other clicks or typing interrupt an
unfinished streak. The override lasts until a full page reload; the selected theme
still persists normally.
Replies and grading feedback support Markdown. Tutor feedback on an answer stays
inside its practice question panel instead of adding a chat message.
After a multiple-choice submission, the tutor explains the concept, correct answer,
and alternatives. Correctness is checked against the saved answer key; if explanation
generation fails, feedback shows the correct answer and saved grading guidance.
New tests shuffle independent answer options once and save that order for replays,
reloads, and grading. Existing tests and source answers that refer to other option
positions keep their original order.
New messages appear immediately,
with a typing indicator and a short reply entrance animation; reduced motion is
respected. Subject links open a subject, and separate controls fold its chat list.
The sidebar keeps its slim scrollbar and the conversation keeps its own scrolling.
Study actions fill an editable prompt in the composer; generation starts when you send it.
Progress appears only in the requesting conversation.
Short summaries explain the main ideas with context and examples, typically 350–550
words for a broad lesson. Tutors can embed relevant source illustrations in replies
and attach them to practice questions; generated process diagrams are labeled separately.
Source images require subject access and are read from saved PNG/JPEG/WebP uploads,
DOCX embedded images, or supported raster images on retrieved PDF pages. Vector-only
PDF figures and unsupported image encodings are not extracted. No external image
generation provider is required; generated visuals are structured process diagrams.

Selecting a different connected project starts a new conversation. An existing chat
can attach a project or remove its project through the selector, and older disconnected
chats can be explicitly reconnected while preserving messages.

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

### API

Use FastAPI's generated [API docs](http://localhost:8000/docs) for routes and schemas.
Known tutor correctness gaps and follow-up work are tracked in
[issues.md](backend/docs/issues.md).

Browser accounts use HttpOnly session cookies and CSRF protection. CLI device tokens
are separate from browser sessions. The knowledge API uses separate admin/read
service keys; never expose those keys in the frontend.

The tutor uses enrolled subjects, saved conversation history, and relevant teacher
materials. Practice first looks for complete exercises in retrieved teacher passages,
preserves their source, and avoids repeating recent exercises across your chats in that subject. It generates
new questions when no suitable exercise is retrieved; material-only requests stay strict. It chooses when to inspect an attached project. Raw tool results are not
saved in chat history, but saved answers may quote code. Relevant file contents are
sent to the configured LLM provider. Model calls, tool calls, time, and context are
bounded. There is no token-spending or monetary budget enforcement.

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

### Accounts, subjects, and demo data

Registration creates a student. Teachers create/edit subjects, upload sources,
and share join codes;
students enter a code to enroll. A newly created subject displays its code once.
Teachers can extract a website’s main article text and up to six PNG/JPEG/WebP
illustrations in the editor, review the preview, and submit the snapshot as one study
source. Images retain their original URL, alt text, captions, section headings and nearby
text in the saved HTML source, so they remain available to retrieval and the tutor’s
existing image flow. Image failures leave the main text available and appear in the preview.
Fetches reject private network addresses, redirects, unsupported image formats and
oversized responses; pages and images requiring JavaScript or login are unsupported.

Demo data lives in one declarative file, [seed.json](backend/examples/seed.json).
The seeder creates or updates the accounts, course enrollment, topics, material
records, and indexed knowledge chunks. Materials are resolved relative to the seed
file and deduplicated by collection and content hash.

For a fresh local database:

1. Copy `backend/.env.example` to `backend/.env`.
2. Set `SEED_TEACHER_PASSWORD`, `SEED_STUDENT_PASSWORD`, and the embedding provider
   values in `backend/.env`.
3. Run `docker compose up -d database`.
4. Install dependencies with `make -C backend sync` and start the backend with
   `make -C backend run`.
5. From another terminal in the repository root, run `make -C backend seed`.

The seeder indexes its materials itself, so it can also run without the backend
process while the database and embedding provider are available.

| Demo role | Email | Password source |
| --- | --- | --- |
| Teacher, Miroslav | `teacher@example.com` | `SEED_TEACHER_PASSWORD` |
| Student, Alex | `student@example.com` | `SEED_STUDENT_PASSWORD` |

The seeded course is **Internet of Things**, with join code `AAAAAA`. Its three English lecture notes cover
device settings and connectivity, MQTT, and the embedded web interface. The seed
command waits until all three materials are indexed and searchable, so the configured
embedding provider must be available. Rerunning it updates the specified accounts,
revokes their browser sessions, and reuses already indexed material.

There are no default demo passwords and startup does not create accounts. Adapt the
JSON file for different users or enrollments and pass a custom path with
`make -C backend seed SEED_FILE=path/to/seed.json`.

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
reads/searches are bounded. The CLI supports macOS and Linux.

The same connection can review saved code changes. Enable **Review saved code
changes** in the selected project's **Review settings** panel. The backend sends the
setting to the connected CLI, which starts or stops watching without a reconnect.
Override `DEBOUNCE_SECONDS` and `IDLE_SECONDS` for faster manual testing:

```sh
make -C backend connect DIR=/absolute/path/to/project DEBOUNCE_SECONDS=1 IDLE_SECONDS=5
```

Watching is off for each new project until that toggle is enabled. The CLI then
snapshots supported code files and submits meaningful changes after 5 seconds of
inactivity. `--debounce-seconds` and
`--idle-seconds` adjust those timings. This is an idle heuristic, not function
completion detection; unsaved IDE edits are not visible. Tree-sitter function
tracking is deferred.

The backend triages candidates and verifies suspected bugs with read-only project
tools before publishing a hint. Review runs outside the chat history. Hints appear
separately in the selected project's workspace and in the CLI terminal. The hint's
follow-up action fills the composer without sending a message. Browser notifications
are optional and require permission through the workspace button; they appear only
while the tab is hidden. Keep the website open for browser delivery.

New saves invalidate older in-flight reviews. Flagged code is rechecked after
further edits; a triage `SKIP` alone does not mark a finding fixed. Active hints
persist across page reloads, while watcher snapshots and pending evaluations reset
on reconnect or backend restart. Source diffs and tool-read code are sent to the
configured model provider. Watcher filtering does not change the existing MCP
filesystem access policy.

Project IDs remain stable across reconnects; each connection gets its own session
ID. Browser hint updates use persisted hint versions so restarting CLI revisions
cannot prevent updates or resolved hints from clearing.
Saved changes and dismissals also invalidate pending reviews through a persisted
per-file generation check in the hint transaction. Dismissed hints stay suppressed
for that revision; a later saved change allows a fresh review.

### Configuration

See [env configuration](backend/docs/environment.md) for loading behavior, defaults, required
values, provider setup, and feature-specific variables. Start from
[backend/.env.example](backend/.env.example) and keep secrets in ignored `.env` files.
Compose overrides the database hostname and storage path for containers as described
in [compose.yaml](compose.yaml).

### Conventions

- Use TypeScript for frontend code and type hints for Python.
- Keep behavior in focused modules and data contracts in schemas/types.
- Label multiple-choice answers consistently as **Option A**, **Option B**, etc.,
  using their saved display order, including in explanations. Option IDs are internal
  identifiers. Avoid parenthesized letters or copyright symbols as labels; see
  [practice option handling](backend/src/backend/services/practice_options.py).
- Use descriptive Conventional Commits, such as `feat(auth): add registration`
  or `fix(chat): preserve retry IDs`. Explain non-obvious decisions.

### Validation and code quality

Keep tests small and focused on behavior that matters to the demo:

- Backend `tests/unit/` runs without external infrastructure; `tests/integration/`
  requires PostgreSQL or a live server. Name files by feature or responsibility.
  Keep database-backed app fixtures in `tests/integration/conftest.py` and shared setup
  in helper modules, never imported from another test file.
- Start with one happy path per feature. Add consequential failure cases and
  regressions for broken flows, data loss, duplicate model requests, or access bugs.
  No coverage target or tests for trivial delegation and framework behavior.
- Assert observable results. Avoid private state, internal call order, exact prompt
  wording, log formatting, and large snapshots. Check call counts only when they
  matter, such as preventing duplicate paid requests.
- Mock external providers, not every internal collaborator. Use explicit times
  and synchronization events instead of real waiting. Prefer plain pytest functions
  for new Python tests; do not rewrite existing classes just for style.
- Keep frontend logic tests in `frontend/tests/` using Node's test runner. Manually
  smoke-test the main browser journey before a demo; comprehensive UI tests are
  outside the current scope. Remove redundant tests when stronger coverage replaces them.

From the repository root:

```sh
make -C backend check
make -C backend test-unit
TEST_DATABASE_URL=postgresql://knowledge:knowledge@localhost:5432/knowledge make -C backend test-integration
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build
```

Backend tests skip database cases without `TEST_DATABASE_URL`. Database tests create
isolated schemas and remove them afterward; the role needs schema creation/deletion
permission. Providers are mocked, so automated checks do not make paid LLM or
embedding calls. Real model quality and browser flows need separate checks.
Run the fast unit and frontend tests while iterating. Run database integration tests
when changing API/persistence behavior and before a demo; a run with skipped
database tests does not verify those flows.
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
