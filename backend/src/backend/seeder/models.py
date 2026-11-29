from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator

from backend.api.accounts import Input, JOIN_CODE_ALPHABET, JOIN_CODE_LENGTH
from backend.schemas.llm import GeneratedQuestion


class SeedUser(Input):
    id: str = Field(min_length=1)
    email: str
    display_name: str
    role: Literal["student", "teacher"]
    password_env: str


class SeedSubject(Input):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    teacher_id: str
    collection: str = Field(min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")
    join_code: str = Field(
        min_length=JOIN_CODE_LENGTH,
        max_length=JOIN_CODE_LENGTH,
        pattern=f"^[{JOIN_CODE_ALPHABET}]+$",
    )


class Membership(Input):
    subject_id: str
    user_id: str


class SeedMaterial(Input):
    subject_id: str
    title: str = Field(min_length=1, max_length=500)
    path: str = Field(min_length=1)

    @field_validator("path")
    @classmethod
    def relative_path(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Material paths must be relative to the seed file")
        return value


class SeedTopic(Input):
    id: str
    subject_id: str
    name: str = Field(min_length=1, max_length=150)


class SeedQuestion(GeneratedQuestion):
    id: str
    version: int = Field(default=1, ge=1)
    subject_id: str
    material_id: str
    material_title: str


class SeedData(Input):
    users: list[SeedUser] = Field(default_factory=list)
    subjects: list[SeedSubject] = Field(default_factory=list)
    memberships: list[Membership] = Field(default_factory=list)
    materials: list[SeedMaterial] = Field(default_factory=list)
    topics: list[SeedTopic] = Field(default_factory=list)
    questions: list[SeedQuestion] = Field(default_factory=list)
