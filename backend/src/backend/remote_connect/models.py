from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RegisterConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    project_id: UUID | None = None


class ConnectionInfo(BaseModel):
    id: str
    name: str
    connected_at: datetime


class ProjectInfo(BaseModel):
    id: str
    name: str
    connected_at: datetime
    connected: bool
