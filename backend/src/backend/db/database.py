from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from psycopg import Connection, sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from backend.core.config import Settings


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
            settings.database_url,
            min_size=1,
            max_size=10,
            open=False,
            kwargs={"row_factory": dict_row, "connect_timeout": 5},
            timeout=10,
        )

    @contextmanager
    def connection(self) -> Generator[Connection[DictRow], None, None]:
        with self.pool.connection() as conn:
            yield conn

    def open(self) -> None:
        self.pool.open(wait=True, timeout=15)
        try:
            self.initialize()
        except Exception:
            self.pool.close()
            raise

    def initialize(self) -> None:
        with self.connection() as conn:
            # Serialize schema creation across API processes.
            conn.execute("SELECT pg_advisory_xact_lock(7182401)")
            conn.execute(Path(__file__).with_name("schema.sql").read_bytes())
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS knowledge_config (id integer PRIMARY KEY, identity text NOT NULL)"
            )
            conn.execute(
                "INSERT INTO knowledge_config VALUES (1, %s) ON CONFLICT DO NOTHING",
                (self.settings.index_identity,),
            )
            stored = conn.execute(
                "SELECT identity FROM knowledge_config WHERE id = 1"
            ).fetchone()
            assert stored is not None
            if stored["identity"] != self.settings.index_identity:
                raise RuntimeError(
                    "Embedding/chunk configuration differs from the stored index. Use a new database or rebuild the index before changing it."
                )
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    id uuid PRIMARY KEY,
                    kind text NOT NULL CHECK (kind IN ('file', 'link')),
                    title text NOT NULL,
                    collection text NOT NULL,
                    filename text,
                    media_type text,
                    size_bytes bigint NOT NULL DEFAULT 0,
                    sha256 text,
                    url text,
                    description text NOT NULL DEFAULT '',
                    status text NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'processing', 'ready', 'failed')),
                    error text,
                    chunk_count integer NOT NULL DEFAULT 0,
                    job_token uuid,
                    created_at timestamptz NOT NULL DEFAULT now(),
                    updated_at timestamptz NOT NULL DEFAULT now(),
                    UNIQUE (collection, sha256),
                    UNIQUE (collection, url)
                )
            """)
            conn.execute(
                sql.SQL("""
                CREATE TABLE IF NOT EXISTS chunks (
                    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    ordinal integer NOT NULL,
                    text text NOT NULL,
                    page integer,
                    embedding vector({dimensions}) NOT NULL,
                    UNIQUE (document_id, ordinal)
                )
            """).format(dimensions=sql.Literal(self.settings.embedding_dimensions))
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS documents_collection_id ON documents(collection, id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS documents_queue ON documents(updated_at) WHERE status IN ('queued', 'processing')"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)"
            )

            conn.execute("""
                CREATE TABLE IF NOT EXISTS material_reviews (
                    document_id uuid PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
                    source_updated_at timestamptz NOT NULL,
                    status text NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'processing', 'completed', 'failed')),
                    next_ordinal integer NOT NULL DEFAULT 0,
                    sections jsonb NOT NULL DEFAULT '[]',
                    error text,
                    job_token uuid,
                    updated_at timestamptz NOT NULL DEFAULT now()
                )
            """)

            conn.execute(
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS corrections jsonb NOT NULL DEFAULT '[]'"
            )
