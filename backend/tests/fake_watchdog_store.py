from datetime import UTC, datetime

from backend.schemas.watchdog import CodeCandidate, WatchdogProjectSettings


class FakeStore:
    def __init__(self, existing: list[dict] | None = None) -> None:
        self.upserts: list[tuple[CodeCandidate, str, str]] = []
        self.clears: list[CodeCandidate] = []
        self.existing = existing or []
        self.generation = 1
        self.suppressed = False
        self.enabled = True
        self.code = None

    def accept_change(self, item, user_id: str) -> int | None:
        code = (item.session_id, item.revision, item.content_hash)
        if self.code != code:
            self.generation += 1
            self.suppressed = False
            self.code = code
        return None if self.suppressed else self.generation

    def review_generation(
        self,
        item: CodeCandidate,
        user_id: str,
        require_enabled: bool = False,
    ) -> int | None:
        if require_enabled and not self.enabled:
            return None
        return None if self.suppressed else self.generation

    def invalidate_project(self, project_id: str) -> None:
        self.generation += 1

    def settings(self, project_id: str, user_id: str) -> WatchdogProjectSettings:
        return WatchdogProjectSettings(
            enabled=True, triage_model="cheap", cooldown_seconds=0
        )

    def active_hints_for_path(self, project_id: str, path: str) -> list[dict]:
        return self.existing

    def upsert_hint(
        self, item: CodeCandidate, user_id: str, message: str, generation: int
    ) -> dict | None:
        if generation != self.generation or self.suppressed:
            return None
        self.upserts.append((item, user_id, message))
        self.generation += 1
        return {
            "id": "hint",
            "session_id": item.session_id,
            "hint_version": 1,
            "path": item.path,
            "revision": item.revision,
            "content_hash": item.content_hash,
            "start_line": 1,
            "end_line": 1,
            "message": message,
            "event_id": "hint-event",
            "created_at": datetime.now(UTC),
            "promoted": False,
        }

    def clear_hint(
        self, item: CodeCandidate, user_id: str, generation: int
    ) -> dict | None:
        if generation != self.generation or self.suppressed:
            return None
        self.clears.append(item)
        self.generation += 1
        return {
            "id": "hint",
            "session_id": item.session_id,
            "hint_version": 1,
            "path": item.path,
            "revision": item.revision,
            "content_hash": item.content_hash,
            "start_line": 1,
            "end_line": 1,
            "message": "A concrete bug",
            "event_id": "clear-event",
            "created_at": datetime.now(UTC),
            "promoted": False,
        }
