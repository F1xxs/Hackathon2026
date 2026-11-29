CREATE TABLE IF NOT EXISTS app_users (
    id text PRIMARY KEY, email text NOT NULL UNIQUE, password_hash text NOT NULL,
    display_name text NOT NULL, role text NOT NULL CHECK (role IN ('student','teacher'))
);
CREATE TABLE IF NOT EXISTS app_sessions (
    token_hash text PRIMARY KEY, user_id text NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    csrf_token text NOT NULL, expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_limits (
    key text PRIMARY KEY, attempts integer NOT NULL, resets_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS subjects (
    id text PRIMARY KEY, name text NOT NULL, teacher_id text NOT NULL REFERENCES app_users(id),
    collection text NOT NULL UNIQUE, join_code text NOT NULL
);
ALTER TABLE subjects ADD COLUMN IF NOT EXISTS join_code text;
ALTER TABLE subjects ADD COLUMN IF NOT EXISTS analytics_cleared_before timestamptz;
-- Upgrade databases that used -infinity as the "never cleared" sentinel.
-- psycopg cannot decode infinite timestamps; NULL has the same analytics meaning.
ALTER TABLE subjects ALTER COLUMN analytics_cleared_before DROP DEFAULT;
ALTER TABLE subjects ALTER COLUMN analytics_cleared_before DROP NOT NULL;
UPDATE subjects SET analytics_cleared_before=NULL
WHERE analytics_cleared_before='-infinity'::timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS subjects_join_code ON subjects(join_code);
DO $$
DECLARE subject_row record;
BEGIN
    FOR subject_row IN SELECT id FROM subjects WHERE join_code IS NULL LOOP
        LOOP
            BEGIN
                UPDATE subjects SET join_code=upper(substr(md5(random()::text), 1, 6))
                WHERE id=subject_row.id;
                EXIT;
            EXCEPTION WHEN unique_violation THEN
                NULL;
            END;
        END LOOP;
    END LOOP;
END $$;
ALTER TABLE subjects ALTER COLUMN join_code SET NOT NULL;
CREATE TABLE IF NOT EXISTS memberships (
    subject_id text REFERENCES subjects(id) ON DELETE CASCADE,
    user_id text REFERENCES app_users(id) ON DELETE CASCADE, PRIMARY KEY(subject_id,user_id)
);
CREATE TABLE IF NOT EXISTS chats (
    id text PRIMARY KEY, subject_id text NOT NULL REFERENCES subjects(id),
    user_id text NOT NULL REFERENCES app_users(id), title text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE chats ADD COLUMN IF NOT EXISTS connection_id text;
ALTER TABLE chats ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
ALTER TABLE chats ADD COLUMN IF NOT EXISTS project_events jsonb NOT NULL DEFAULT '[]'::jsonb;
CREATE TABLE IF NOT EXISTS topics (
    id text PRIMARY KEY, subject_id text NOT NULL REFERENCES subjects(id), name text NOT NULL,
    UNIQUE(subject_id,name)
);
CREATE TABLE IF NOT EXISTS question_clusters (
    id text PRIMARY KEY, topic_id text NOT NULL REFERENCES topics(id),
    representative_question text NOT NULL, UNIQUE(topic_id,representative_question)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id text PRIMARY KEY, chat_id text NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role text NOT NULL CHECK(role IN ('user','assistant')), content text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    client_message_id text, reply_to text UNIQUE REFERENCES chat_messages(id),
    analytics_status text NOT NULL DEFAULT 'pending', topic_id text REFERENCES topics(id),
    cluster_id text REFERENCES question_clusters(id), test jsonb,
    UNIQUE(chat_id,client_message_id)
);
CREATE TABLE IF NOT EXISTS practice_questions (
    id text NOT NULL, version integer NOT NULL DEFAULT 1,
    subject_id text NOT NULL REFERENCES subjects(id), topic_id text NOT NULL REFERENCES topics(id),
    public jsonb NOT NULL, answer_key text, rubric text NOT NULL DEFAULT '',
    PRIMARY KEY(id,version)
);
CREATE TABLE IF NOT EXISTS test_presentations (
    id text PRIMARY KEY, chat_id text NOT NULL REFERENCES chats(id),
    question_id text NOT NULL, question_version integer NOT NULL,
    client_request_id text, request jsonb NOT NULL,
    presented_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY(question_id,question_version) REFERENCES practice_questions(id,version),
    UNIQUE(chat_id,client_request_id)
);
ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS references_test_id text REFERENCES test_presentations(id);
CREATE TABLE IF NOT EXISTS test_attempts (
    id text PRIMARY KEY, test_id text NOT NULL REFERENCES test_presentations(id),
    user_id text NOT NULL REFERENCES app_users(id), question_id text NOT NULL, question_version integer NOT NULL,
    client_attempt_id text NOT NULL, answer jsonb NOT NULL, attempt_number integer NOT NULL,
    submitted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    grading_status text NOT NULL DEFAULT 'pending', result text, grading_method text NOT NULL, feedback text,
    UNIQUE(test_id,client_attempt_id), UNIQUE(user_id,question_id,question_version,attempt_number)
);
CREATE TABLE IF NOT EXISTS teaching_insights (
    subject_id text NOT NULL REFERENCES subjects(id), period_from timestamptz NOT NULL,
    period_to timestamptz NOT NULL, status text NOT NULL DEFAULT 'pending', data jsonb,
    generated_at timestamptz, evidence_updated_at timestamptz,
    PRIMARY KEY(subject_id,period_from,period_to)
);
-- No document FK: originals still need removal after their database rows are gone.
CREATE TABLE IF NOT EXISTS pending_file_deletions (
    document_id uuid PRIMARY KEY
);
CREATE INDEX IF NOT EXISTS chats_owner ON chats(user_id,subject_id,updated_at);
CREATE INDEX IF NOT EXISTS messages_chat ON chat_messages(chat_id,created_at,id);
CREATE INDEX IF NOT EXISTS messages_pending ON chat_messages(analytics_status) WHERE role='user';
CREATE INDEX IF NOT EXISTS attempts_pending ON test_attempts(grading_status);
CREATE INDEX IF NOT EXISTS presentations_question ON test_presentations(question_id,question_version,presented_at);

CREATE TABLE IF NOT EXISTS remote_devices (
    id text PRIMARY KEY, user_id text NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    name text NOT NULL, token_hash text NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS remote_device_requests (
    device_hash text PRIMARY KEY, user_code text NOT NULL UNIQUE, name text NOT NULL,
    expires_at timestamptz NOT NULL, user_id text REFERENCES app_users(id) ON DELETE CASCADE,
    approved boolean
);
CREATE TABLE IF NOT EXISTS remote_projects (
    id text PRIMARY KEY, user_id text NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    device_id text REFERENCES remote_devices(id) ON DELETE SET NULL,
    name text NOT NULL, connected_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS watchdog_project_settings (
    project_id text PRIMARY KEY REFERENCES remote_projects(id) ON DELETE CASCADE,
    enabled boolean NOT NULL DEFAULT false,
    triage_model text NOT NULL DEFAULT '',
    cooldown_seconds double precision NOT NULL DEFAULT 30 CHECK (cooldown_seconds >= 0 AND cooldown_seconds <= 600),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS watchdog_hints (
    id text PRIMARY KEY,
    project_id text NOT NULL REFERENCES remote_projects(id) ON DELETE CASCADE,
    path text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    content_hash text NOT NULL,
    start_line integer NOT NULL CHECK (start_line > 0),
    end_line integer NOT NULL CHECK (end_line >= start_line),
    message text NOT NULL,
    verification_status text NOT NULL DEFAULT 'verified' CHECK (verification_status IN ('verified')),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'dismissed', 'cleared')),
    event_id text NOT NULL,
    session_id text NOT NULL DEFAULT 'legacy',
    hint_version bigint NOT NULL DEFAULT 1 CHECK (hint_version > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    promoted_at timestamptz,
    dismissed_at timestamptz,
    cleared_at timestamptz
);
CREATE TABLE IF NOT EXISTS watchdog_file_states (
    project_id text NOT NULL REFERENCES remote_projects(id) ON DELETE CASCADE,
    path text NOT NULL,
    session_id text NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    content_hash text NOT NULL,
    generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
    suppressed boolean NOT NULL DEFAULT false,
    PRIMARY KEY (project_id,path)
);
ALTER TABLE watchdog_hints ADD COLUMN IF NOT EXISTS session_id text NOT NULL DEFAULT 'legacy';
ALTER TABLE watchdog_hints ADD COLUMN IF NOT EXISTS hint_version bigint NOT NULL DEFAULT 1 CHECK (hint_version > 0);
CREATE UNIQUE INDEX IF NOT EXISTS watchdog_hints_active_path
    ON watchdog_hints(project_id, path) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS watchdog_hints_active_project
    ON watchdog_hints(project_id, created_at) WHERE status = 'active';
