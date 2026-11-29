from typing import Any, Literal

from backend.schemas.watchdog import ClearHint, TutorHint


def tutor_hint_event(project_id: str, hint: dict[str, Any]) -> dict[str, Any]:
    return TutorHint(
        **_identity(project_id, hint),
        message=hint["message"],
        created_at=hint["created_at"],
        promoted=hint["promoted"],
    ).model_dump(mode="json")


def clear_hint_event(
    project_id: str,
    hint: dict[str, Any],
    verification: Literal["resolved", "dismissed"] = "resolved",
) -> dict[str, Any]:
    reason = (
        "Dismissed by user."
        if verification == "dismissed"
        else "Verification confirmed the issue is resolved."
    )
    return ClearHint(
        **_identity(project_id, hint),
        reason=reason,
        verification=verification,
    ).model_dump(mode="json")


def _identity(project_id: str, hint: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": hint["event_id"],
        "hint_id": hint["id"],
        "hint_version": hint["hint_version"],
        "project_id": project_id,
        "session_id": hint["session_id"],
        "path": hint["path"],
        "revision": hint["revision"],
        "content_hash": hint["content_hash"],
        "range": {"start_line": hint["start_line"], "end_line": hint["end_line"]},
    }
