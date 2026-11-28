#!/usr/bin/env bash
# Rebuild only the derived knowledge index; retain accounts, subjects and sources.
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

docker compose ps >/dev/null

# Read the effective container configuration, never copy credentials into SQL.
lecly_index_identity=$(docker compose run --rm --no-deps backend uv run python -c '
from pathlib import Path
import psycopg
from backend.core.config import Settings
s = Settings()
if s.embedding_model != "bge-m3" or s.embedding_dimensions != 1024:
    raise SystemExit("Expected EMBEDDING_MODEL=bge-m3 and EMBEDDING_DIMENSIONS=1024; no changes made.")
with psycopg.connect(s.database_url) as conn:
    files = conn.execute("SELECT id FROM documents WHERE kind = %s", ("file",)).fetchall()
missing = [str(row[0]) for row in files if not (s.storage_dir / str(row[0])).is_file()]
if missing:
    raise SystemExit(f"Original files are missing for {len(missing)} documents; restore files before rebuilding. No changes made.")
print(s.index_identity)
')

mkdir -p .local/backups
lecly_backup=".local/backups/knowledge-before-bge-m3-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
docker compose stop backend
# Resume the API even if a later step fails. SQL changes below are transactional.
trap 'docker compose up -d --no-deps backend' EXIT

docker compose exec -T database pg_dump -U knowledge -d knowledge -Fc > "$lecly_backup"
test -s "$lecly_backup"
printf 'Database backup: %s\n' "$lecly_backup"

docker compose exec -T database psql -U knowledge -d knowledge \
  -v ON_ERROR_STOP=1 -v "index_identity=$lecly_index_identity" <<'SQL'
BEGIN;
SELECT pg_advisory_xact_lock(7182401);
LOCK TABLE documents, chunks IN ACCESS EXCLUSIVE MODE;
TRUNCATE TABLE chunks;
DROP INDEX IF EXISTS chunks_embedding;
ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1024);
CREATE INDEX chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
UPDATE documents
SET status = 'queued', error = NULL, chunk_count = 0, job_token = NULL, updated_at = now();
INSERT INTO knowledge_config (id, identity) VALUES (1, :'index_identity')
ON CONFLICT (id) DO UPDATE SET identity = EXCLUDED.identity;
COMMIT;
SELECT status, count(*) FROM documents GROUP BY status ORDER BY status;
SQL

printf 'Index reset to bge-m3/1024. Documents will be reprocessed when the backend starts.\n'
