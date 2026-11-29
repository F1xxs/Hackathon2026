import hashlib

from backend.schemas.watchdog import CodeCandidate

HASH_A = hashlib.sha256(b"before").hexdigest()


HASH_B = hashlib.sha256(b"after").hexdigest()


def candidate(revision: int = 2, digest: str = HASH_B) -> CodeCandidate:
    return CodeCandidate(
        event_id=f"event-{revision}",
        session_id="session",
        project_id="project",
        path="app.py",
        revision=revision,
        content_hash=digest,
        base_hash=HASH_A,
        diff="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-before\n+after",
        range={"start_line": 1, "end_line": 1},
        trigger="idle",
    )


def make_candidate(
    project_id: str,
    path: str = "app.py",
    revision: int = 1,
    session_id: str = "session",
) -> CodeCandidate:
    return CodeCandidate(
        event_id=f"candidate-{path}-{revision}",
        session_id=session_id,
        project_id=project_id,
        path=path,
        revision=revision,
        content_hash=hashlib.sha256(b"new").hexdigest(),
        base_hash=hashlib.sha256(b"old").hexdigest(),
        diff="--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+new",
        range={"start_line": 2, "end_line": 4},
        trigger="idle",
    )


def persist_hint(store, candidate, user_id, message):
    assert store.accept_change(candidate, user_id) is not None
    generation = store.review_generation(candidate, user_id)
    assert generation is not None
    hint = store.upsert_hint(candidate, user_id, message, generation)
    assert hint is not None
    return hint


def resolve_hint(store, candidate, user_id):
    assert store.accept_change(candidate, user_id) is not None
    generation = store.review_generation(candidate, user_id)
    assert generation is not None
    return store.clear_hint(candidate, user_id, generation)
