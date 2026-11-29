import difflib
import hashlib
from dataclasses import dataclass
from uuid import uuid4


EMPTY_HASH = hashlib.sha256(b"").hexdigest()


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


def meaningful_change(before: str, after: str) -> bool:
    return before != after


def changed_range(before: str, after: str) -> dict[str, int]:
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    matcher = difflib.SequenceMatcher(a=before_lines, b=after_lines, autojunk=False)
    starts: list[int] = []
    ends: list[int] = []
    for tag, before_start, before_end, after_start, after_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag in {"delete", "replace"}:
            starts.append(before_start + 1)
            ends.append(max(before_start + 1, before_end))
        if tag in {"insert", "replace"}:
            starts.append(after_start + 1)
            ends.append(max(after_start + 1, after_end))
    if not starts:
        return {"start_line": 1, "end_line": 1}
    start = max(1, min(starts))
    end = max(start, max(ends))
    return {"start_line": start, "end_line": end}


@dataclass(frozen=True)
class Snapshot:
    content: str
    digest: str
    size: int


@dataclass
class RevisionCounter:
    current: int = 0

    def next(self) -> int:
        self.current += 1
        return self.current


@dataclass
class PendingChange:
    before: str
    after: str
    revision: int
    changed_at: float
    deleted: bool
    range: dict[str, int]


class WatchState:
    MAX_FILES = 1000
    MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024
    MAX_DIFF_BYTES = 15000

    def __init__(
        self,
        project_id: str,
        session_id: str,
        debounce_seconds: float = 3,
        idle_seconds: float = 5,
        revisions: RevisionCounter | None = None,
    ) -> None:
        self.project_id = project_id
        self.session_id = session_id
        self.debounce_seconds = debounce_seconds
        self.idle_seconds = idle_seconds
        self.snapshots: dict[str, Snapshot] = {}
        self.pending: dict[str, PendingChange] = {}
        self.revisions = revisions or RevisionCounter()
        self.snapshot_bytes = 0

    def baseline(self, path: str, content: str) -> bool:
        if path in self.snapshots:
            return True
        size = len(content.encode())
        if len(self.snapshots) >= self.MAX_FILES or self.snapshot_bytes + size > self.MAX_SNAPSHOT_BYTES:
            return False
        digest = content_hash(content)
        self.snapshots[path] = Snapshot(content, digest, size)
        self.snapshot_bytes += size
        return True

    def forget(self, path: str) -> None:
        snapshot = self.snapshots.pop(path, None)
        if snapshot is not None:
            self.snapshot_bytes -= snapshot.size
        self.pending.pop(path, None)

    def invalidate(self, path: str) -> dict:
        revision = self.revisions.next()
        event = {
            "type": "code_changed",
            "version": 1,
            "event_id": str(uuid4()),
            "session_id": self.session_id,
            "project_id": self.project_id,
            "path": path,
            "revision": revision,
            # An unavailable file must never match a previously reviewed digest.
            "content_hash": content_hash(f"unavailable:{uuid4()}"),
            "deleted": False,
            "range": {"start_line": 1, "end_line": 1},
        }
        self.forget(path)
        return event

    def changed(self, path: str, content: str | None, now: float) -> dict | None:
        before_snapshot = self.snapshots.get(path)
        before = before_snapshot.content if before_snapshot else ""
        after = content or ""
        after_digest = content_hash(after)
        deleted = content is None
        if before_snapshot is not None and before_snapshot.digest == after_digest and not deleted:
            return None
        if before_snapshot is None and deleted:
            return None
        if before_snapshot is None and len(self.snapshots) >= self.MAX_FILES:
            return self.invalidate(path)
        size = self.snapshot_bytes - (before_snapshot.size if before_snapshot else 0) + len(after.encode())
        if size > self.MAX_SNAPSHOT_BYTES:
            return self.invalidate(path)

        pending = self.pending.get(path)
        original = pending.before if pending else before
        self.snapshot_bytes = size
        if deleted:
            self.snapshots.pop(path, None)
        else:
            self.snapshots[path] = Snapshot(after, after_digest, len(after.encode()))
        revision = self.revisions.next()
        line_range = changed_range(original, after)
        if not meaningful_change(original, after):
            self.pending.pop(path, None)
        else:
            self.pending[path] = PendingChange(
                before=original,
                after=after,
                revision=revision,
                changed_at=now,
                deleted=deleted,
                range=line_range,
            )
        return {
            "type": "code_changed",
            "version": 1,
            "event_id": str(uuid4()),
            "session_id": self.session_id,
            "project_id": self.project_id,
            "path": path,
            "revision": revision,
            "content_hash": after_digest,
            "deleted": deleted,
            "range": line_range,
        }

    def ready(self, now: float) -> list[dict]:
        candidates: list[dict] = []
        quiet_after = max(self.debounce_seconds, self.idle_seconds)
        for path, change in list(self.pending.items()):
            if now - change.changed_at < quiet_after:
                continue
            self.pending.pop(path, None)
            diff = "\n".join(difflib.unified_diff(
                change.before.split("\n"),
                change.after.split("\n"),
                fromfile=path,
                tofile=path,
                lineterm="",
            ))
            encoded = diff.encode()
            if len(encoded) > self.MAX_DIFF_BYTES:
                diff = encoded[:self.MAX_DIFF_BYTES].decode("utf-8", errors="ignore").rstrip()
                diff += "\n[Diff truncated]"
            if not diff:
                continue
            candidates.append({
                "type": "code_candidate",
                "version": 1,
                "event_id": str(uuid4()),
                "session_id": self.session_id,
                "project_id": self.project_id,
                "path": path,
                "revision": change.revision,
                "content_hash": content_hash(change.after),
                "base_hash": content_hash(change.before),
                "diff": diff,
                "range": change.range,
                "trigger": "idle",
                "deleted": change.deleted,
            })
        return candidates
