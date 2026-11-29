-- Additive, idempotent migration for existing installations and fresh databases.
CREATE TABLE IF NOT EXISTS material_topics (
    id uuid PRIMARY KEY,
    subject_id text NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 200),
    parent_id uuid,
    UNIQUE (id, subject_id),
    FOREIGN KEY (parent_id, subject_id) REFERENCES material_topics(id, subject_id) ON DELETE CASCADE,
    CHECK (parent_id IS NULL OR parent_id <> id)
);
CREATE INDEX IF NOT EXISTS material_topics_parent ON material_topics(subject_id, parent_id);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS topic_id uuid REFERENCES material_topics(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS documents_topic ON documents(collection, topic_id, id);
