"""Teacher-managed source organization, separate from analytics topics."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

TopicName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$"
    ),
]


class MaterialInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TopicCreate(MaterialInput):
    name: TopicName
    parent_id: UUID | None = Field(
        default=None, description="Parent in this subject; null creates a root topic."
    )


class TopicUpdate(MaterialInput):
    name: TopicName | None = None
    parent_id: UUID | None = Field(
        default=None,
        description="Omit to keep the parent; null moves the topic to the root.",
    )

    @model_validator(mode="after")
    def valid_patch(self) -> "TopicUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide a name or parent_id")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Topic name cannot be null")
        return self


class MaterialTopic(BaseModel):
    id: UUID
    subject_id: str
    name: str
    parent_id: UUID | None
    source_count: int = Field(
        default=0,
        description="Number of directly assigned sources, excluding sub-topics.",
    )


class MaterialAssignment(MaterialInput):
    document_ids: list[UUID] = Field(min_length=1, max_length=100)
    topic_id: UUID | None = Field(
        description="Destination topic in the same subject; null removes the assignment without deleting sources."
    )
