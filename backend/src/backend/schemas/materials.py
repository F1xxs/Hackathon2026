from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.knowledge import LinkInput


class SectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    type: Literal["lecture", "week", "part"]
    number: int | None = Field(default=None, ge=0)
    title: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00]+$")
    sort_order: int = 0


class Section(SectionInput):
    id: UUID
    subject_id: str


class MoveMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section_id: UUID | None


class SectionOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section_ids: list[UUID] = Field(max_length=1000)


class SubjectLinks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section_id: UUID | None = None
    links: list[LinkInput] = Field(min_length=1, max_length=100)


class Analysis(BaseModel):
    id: UUID
    material_id: UUID
    kind: Literal["image", "page", "slide"]
    position: int
    source_text: str
    extracted_text: str
    visual_description: str
    uncertainty: str
    status: str
    error: str | None
    model: str | None
    analysis_version: int
    updated_at: datetime
    image_url: str | None = None


class TeacherAnalysis(Analysis):
    teacher_notes: str
