from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HASH_PATTERN = r"^[a-f0-9]{64}$"


class WatchdogProjectSettings(BaseModel):
    enabled: bool = False
    triage_model: str = Field(default="", max_length=200)
    cooldown_seconds: float = Field(default=30, ge=0, le=600)


class WatchdogSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    triage_model: str | None = Field(default=None, max_length=200)
    cooldown_seconds: float | None = Field(default=None, ge=0, le=600)

    @model_validator(mode="after")
    def has_change(self) -> "WatchdogSettingsUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one watchdog setting")
        return self


class ChangedRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_line: int = Field(ge=1, le=1_000_000)
    end_line: int = Field(ge=1, le=1_000_000)

    @model_validator(mode="after")
    def ordered(self) -> "ChangedRange":
        if self.end_line < self.start_line:
            raise ValueError("end_line must be at least start_line")
        return self


class _ProjectEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    event_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)


class _CodeEvent(_ProjectEvent):
    path: str = Field(min_length=1, max_length=4096)
    revision: int = Field(ge=1)
    content_hash: str = Field(pattern=HASH_PATTERN)
    deleted: bool = False
    range: ChangedRange

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or "\x00" in value or value == ".":
            raise ValueError("Expected a project-relative file path")
        return path.as_posix()


class CodeChanged(_CodeEvent):
    type: Literal["code_changed"] = "code_changed"


class CodeCandidate(_CodeEvent):
    type: Literal["code_candidate"] = "code_candidate"
    base_hash: str = Field(pattern=HASH_PATTERN)
    diff: str = Field(min_length=1, max_length=20000)
    trigger: Literal["idle"] = "idle"


class TutorHint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["tutor_hint"] = "tutor_hint"
    version: Literal[1] = 1
    event_id: str = Field(min_length=1, max_length=128)
    hint_id: str = Field(min_length=1, max_length=128)
    hint_version: int = Field(ge=1)
    project_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    path: str = Field(min_length=1, max_length=4096)
    revision: int = Field(ge=1)
    content_hash: str = Field(pattern=HASH_PATTERN)
    range: ChangedRange
    message: str = Field(min_length=1, max_length=800)
    verification: Literal["verified"] = "verified"
    created_at: datetime
    promoted: bool = False


class ClearHint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["clear_hint"] = "clear_hint"
    version: Literal[1] = 1
    event_id: str = Field(min_length=1, max_length=128)
    hint_id: str = Field(min_length=1, max_length=128)
    hint_version: int = Field(ge=1)
    project_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    path: str = Field(min_length=1, max_length=4096)
    revision: int = Field(ge=1)
    content_hash: str = Field(pattern=HASH_PATTERN)
    range: ChangedRange
    reason: str = Field(min_length=1, max_length=200)
    verification: Literal["resolved", "dismissed"] = "resolved"


class Verification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["bug", "resolved", "unknown"]
    message: str = Field(default="", max_length=800)

    @field_validator("message")
    @classmethod
    def trim_message(cls, value: str) -> str:
        return value.strip()


class PromoteHint(BaseModel):
    hint_id: str
    chat_context: str
    promoted_at: datetime
