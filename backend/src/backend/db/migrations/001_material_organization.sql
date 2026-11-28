CREATE TABLE material_sections (
    id uuid PRIMARY KEY, subject_id text NOT NULL REFERENCES subjects(id),
    type text NOT NULL CHECK(type IN ('lecture','week','part')),
    number integer CHECK(number >= 0), title text NOT NULL, sort_order integer NOT NULL DEFAULT 0,
    UNIQUE(id,subject_id)
);
ALTER TABLE documents ADD COLUMN subject_id text REFERENCES subjects(id);
ALTER TABLE documents ADD COLUMN section_id uuid;
ALTER TABLE documents ADD CONSTRAINT documents_section_subject
    FOREIGN KEY(section_id,subject_id) REFERENCES material_sections(id,subject_id)
    ON DELETE SET NULL (section_id);
UPDATE documents d SET subject_id=s.id FROM subjects s WHERE d.collection=s.collection;
UPDATE documents SET status='failed',error='Subject assignment required; use the explicit legacy assignment command.'
    WHERE subject_id IS NULL;
CREATE INDEX documents_subject_section ON documents(subject_id,section_id,id);
CREATE TABLE material_analyses (
    id uuid PRIMARY KEY, material_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK(kind IN ('image','page','slide')), position integer NOT NULL CHECK(position>0),
    source_text text NOT NULL DEFAULT '', extracted_text text NOT NULL DEFAULT '',
    visual_description text NOT NULL DEFAULT '', teacher_notes text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','processing','ready','failed')),
    error text, model text, analysis_version integer NOT NULL, fingerprint text NOT NULL,
    image_name text, needs_vision boolean NOT NULL DEFAULT false,
    uncertainty text NOT NULL DEFAULT '', updated_at timestamptz NOT NULL DEFAULT now(),
    embedded_images jsonb NOT NULL DEFAULT '[]',
    UNIQUE(material_id,kind,position,analysis_version)
);
ALTER TABLE chunks ADD COLUMN analysis_id uuid REFERENCES material_analyses(id) ON DELETE SET NULL;
ALTER TABLE chat_messages ADD COLUMN sources jsonb NOT NULL DEFAULT '[]';
CREATE TABLE ai_usage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, task text NOT NULL, model text NOT NULL,
    material_id uuid, analysis_id uuid, input_tokens bigint, output_tokens bigint,
    image_count integer NOT NULL DEFAULT 0, attempt integer NOT NULL DEFAULT 1,
    status integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE file_cleanup (material_id uuid PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now());
