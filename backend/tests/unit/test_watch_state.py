import pytest

from cli.watch_state import RevisionCounter, WatchState, content_hash


@pytest.mark.parametrize("before,after", [
    ("value = 1\n", "  value   =   1\n"),
    ("if ready:\n    start()\n", "if ready:\nstart()\n"),
    ('label = "a b"\n', 'label = "ab"\n'),
    ("value = 1", "value = 1\n"),
    ("value = 1\n", "value = 1\r\n"),
])
def test_all_content_changes_queue_a_candidate(before: str, after: str) -> None:
    state = WatchState("project", "session", debounce_seconds=3, idle_seconds=25)
    assert state.baseline("app.py", before)
    event = state.changed("app.py", after, 100)
    assert event is not None
    assert event["type"] == "code_changed"
    ready = state.ready(200)
    assert len(ready) == 1
    assert ready[0]["content_hash"] == content_hash(after)
    assert ready[0]["base_hash"] == content_hash(before)
    assert ready[0]["diff"]


def test_trailing_debounce_and_idle_reset_on_each_change() -> None:
    state = WatchState("project", "session", debounce_seconds=3, idle_seconds=25)
    state.baseline("app.py", "value = 1\n")
    state.changed("app.py", "value = 2\n", 100)
    state.changed("app.py", "value = 3\n", 120)
    assert state.ready(140) == []
    ready = state.ready(145)
    assert len(ready) == 1
    assert ready[0]["revision"] == 2
    assert "+value = 3" in ready[0]["diff"]


def test_recreated_watch_state_keeps_revisions_monotonic() -> None:
    revisions = RevisionCounter()
    first = WatchState("project", "session", revisions=revisions)
    first.baseline("app.py", "value = 1\n")
    previous = first.changed("app.py", "value = 2\n", 1)
    assert previous is not None

    restarted = WatchState("project", "session", revisions=revisions)
    restarted.baseline("app.py", "value = 2\n")
    current = restarted.changed("app.py", "value = 3\n", 2)
    assert current is not None
    assert current["revision"] > previous["revision"]


def test_atomic_save_coalesces_a_transient_delete_with_the_final_content() -> None:
    state = WatchState("project", "session", debounce_seconds=1, idle_seconds=1)
    state.baseline("app.py", "value = 1\n")
    state.changed("app.py", None, 10)
    state.changed("app.py", "value = 2\n", 10.1)
    ready = state.ready(12)
    assert len(ready) == 1
    assert ready[0]["deleted"] is False
    assert "-value = 1" in ready[0]["diff"]
    assert "+value = 2" in ready[0]["diff"]


def test_create_delete_and_rename_produce_bound_events() -> None:
    state = WatchState("project", "session", debounce_seconds=1, idle_seconds=1)
    created = state.changed("new.py", "print('new')\n", 1)
    assert created is not None and created["range"]["start_line"] == 1
    assert len(state.ready(2)) == 1
    deleted = state.changed("new.py", None, 3)
    assert deleted is not None and deleted["deleted"] is True
    assert len(state.ready(4)) == 1
    state.baseline("old.py", "print('old')\n")
    state.changed("old.py", None, 5)
    state.changed("renamed.py", "print('old')\n", 5)
    events = state.ready(6)
    assert {event["path"] for event in events} == {"old.py", "renamed.py"}


def test_unchanged_content_and_reverted_edits_do_not_queue_candidates() -> None:
    state = WatchState("project", "session")
    state.baseline("app.py", "value = 1\n")
    assert state.changed("app.py", "value = 1\n", 1) is None
    state.changed("app.py", "value = 2\n", 2)
    assert state.changed("app.py", "value = 1\n", 3) is not None
    assert state.ready(100) == []


@pytest.mark.parametrize("stage", ["pending", "deleted", "reviewing", "reviewing_deletion"])
def test_invalidation_supersedes_old_changes_without_a_candidate(stage: str) -> None:
    state = WatchState("project", "session")
    state.baseline("app.py", "value = 1\n")
    previous = state.changed("app.py", None if stage in {"deleted", "reviewing_deletion"} else "value = 2\n", 1)
    assert previous is not None
    if stage in {"reviewing", "reviewing_deletion"}:
        assert len(state.ready(100)) == 1
    invalidated = state.invalidate("app.py")
    assert invalidated is not None
    assert invalidated["type"] == "code_changed"
    assert invalidated["revision"] > previous["revision"]
    assert invalidated["content_hash"] != previous["content_hash"]
    assert state.ready(100) == []
    repeated = state.invalidate("app.py")
    assert repeated["revision"] > invalidated["revision"]
    assert repeated["content_hash"] != invalidated["content_hash"]

    restored = state.changed("app.py", "value = 2\n", 101)
    assert restored is not None
    again = state.invalidate("app.py")
    assert again is not None
    assert again["revision"] > restored["revision"] > invalidated["revision"]
    assert again["content_hash"] != invalidated["content_hash"]
    assert state.ready(200) == []


@pytest.mark.parametrize("budget", ["bytes", "files"])
def test_snapshot_budget_rejection_invalidates_previous_revision(budget: str) -> None:
    state = WatchState("project", "session")
    state.baseline("app.py", "old")
    previous = state.changed("app.py", "new", 1)
    assert previous is not None
    if budget == "bytes":
        state.MAX_SNAPSHOT_BYTES = 3
    if budget == "files":
        previous = state.changed("app.py", None, 2)
        assert previous is not None
        state.MAX_FILES = 1
        assert state.baseline("other.py", "other")
    rejected = state.changed("app.py", "too large", 3)
    assert rejected is not None
    assert rejected["type"] == "code_changed"
    assert rejected["revision"] > previous["revision"]
    assert rejected["content_hash"] != previous["content_hash"]
    assert state.ready(100) == []
    assert state.baseline("replacement.py", "x") is (budget == "bytes")
