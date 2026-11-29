# Environment

Settings are loaded with `pydantic-settings` from [Settings](../src/backend/core/config.py).
Start from [.env.example](../.env.example), copy it to `backend/.env`, and keep real
credentials out of Git. Process environment variables override `.env`; Compose
overrides `DATABASE_URL` and `STORAGE_DIR`.

## Knowledge API

| Variable | Default | Purpose |
| --- | --- | --- |
| `ADMIN_API_KEY` | Empty | Knowledge API admin key. Use 32 or more characters and a different value from the agent key. |
| `AGENT_API_KEY` | Empty | Knowledge API agent key. Use 32 or more characters. |

Generate keys with `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Database and ingestion

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql://knowledge:knowledge@localhost:5432/knowledge` | PostgreSQL connection string. |
| `STORAGE_DIR` | `data/files` | Persistent directory for uploaded source files. |
| `EMBEDDING_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible embeddings endpoint. |
| `EMBEDDING_API_KEY` | Empty | Embedding provider bearer token. It may be empty for an unauthenticated local provider. |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model name. |
| `EMBEDDING_DIMENSIONS` | `1536` | Vector size returned by the embedding model. |
| `EMBEDDING_BATCH_SIZE` | `32` | Texts sent per embedding request. |
| `MAX_FILE_BYTES` | `26214400` | Maximum size of one upload: 25 MiB. |
| `MAX_REQUEST_BYTES` | `262144000` | Maximum request body size: 250 MiB. |
| `CHUNK_SIZE` | `1200` | Maximum chunk size in characters. |
| `CHUNK_OVERLAP` | `200` | Shared characters between adjacent chunks. |
| `WORKER_ENABLED` | `true` | Starts indexing and tutor background workers. |

Changing the embedding endpoint, model, dimensions, chunk size, or overlap requires a
new compatible index and re-ingestion. Set the endpoint to the provider that serves the
selected model; the sample environment leaves provider endpoints blank.

## Retrieval and LLM

| Variable | Default | Purpose |
| --- | --- | --- |
| `RAG_MIN_SCORE` | `0.2` | Minimum similarity for retrieved course material. |
| `TUTOR_PERSONA` | `encouraging` | Tutor style: `encouraging` or `sarcastic`. |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible chat completions endpoint. |
| `LLM_API_KEY` | Empty | Bearer token for tutor, assessment, summary, and watchdog calls. |
| `LLM_MODEL` | Empty | Default LLM model. |
| `LLM_TIMEOUT_SECONDS` | `45` | Timeout for one LLM request. |
| `MATERIAL_REVIEW_MODEL` | Empty | Optional faster model for material reviews, on the same provider. Empty uses `LLM_MODEL`. |
| `MATERIAL_REVIEW_TIMEOUT_SECONDS` | `30` | Shared time allowance for a passage review and any validation repair. Completed passages remain saved after failure. |

Material reviews use concise JSON responses with the schema supplied in the instructions.
For DeepSeek V4/V3.1/V3.2 models, review calls disable thinking mode to avoid spending
this allowance on extended reasoning, and request low reasoning effort as a gateway
fallback. GPT-OSS review calls also request low reasoning effort. Some gateways ignore
these controls; choose a faster `MATERIAL_REVIEW_MODEL` they support in that case.
Other tutor tasks retain their provider behavior.

JSON mode is required. Project chat and watchdog verification also require function
tool calling.

## Browser authentication

| Variable | Default | Purpose |
| --- | --- | --- |
| `ALLOWED_ORIGINS` | Local frontend and API origins | JSON array of trusted website origins. |
| `SESSION_COOKIE_SECURE` | `false` | Restricts session cookies to HTTPS. |
| `AUTH_RATE_LIMIT` | `30` | Authentication attempts per IP and endpoint per 15 minutes. |

## Demo seeding

| Variable | Default | Purpose |
| --- | --- | --- |
| `SEED_TEACHER_PASSWORD` | Empty | Password for the seeded teacher account. Required by `make -C backend seed`. |
| `SEED_STUDENT_PASSWORD` | Empty | Password for the seeded student account. Required by `make -C backend seed`. |

## Remote connection

| Variable | Default | Purpose |
| --- | --- | --- |
| `REMOTE_CONNECT_WEB_URL` | `http://localhost:5173` | Website URL used by CLI browser approval. |

## Vision

| Variable | Default | Purpose |
| --- | --- | --- |
| `VISION_BASE_URL` | `https://api.openai.com/v1` | Vision-capable chat completions endpoint. |
| `VISION_API_KEY` | Empty | Bearer token for image transcription. |
| `VISION_MODEL` | Empty | Model used for image transcription. |

Vision is optional and requires both the API key and model for image uploads.

## Watchdog

| Variable | Default | Purpose |
| --- | --- | --- |
| `WATCHDOG_TRIAGE_MODEL` | Empty | Initial review model. Empty uses `LLM_MODEL`. |
| `WATCHDOG_VERIFICATION_MODEL` | Empty | Bug verification model. Empty uses `LLM_MODEL`. |
| `WATCHDOG_COOLDOWN_SECONDS` | `30` | Delay before reviewing the same file again. |
| `WATCHDOG_RECHECK_COOLDOWN_SECONDS` | `5` | Delay before rechecking a file with an active finding. |
| `WATCHDOG_TIMEOUT_SECONDS` | `60` | Overall review timeout. |
| `WATCHDOG_MAX_PENDING` | `128` | Maximum queued review candidates. |
| `WATCHDOG_WORKERS` | `2` | Concurrent review workers. |
| `WATCHDOG_MAX_CONCURRENT_PER_PROJECT` | `1` | Concurrent reviews allowed for one project. |
| `WATCHDOG_MAX_CONTEXT_CHARS` | `24000` | Evidence context available to one verification. |
