from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RegisterConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)


class ConnectionInfo(BaseModel):
    id: str
    name: str
    connected_at: datetime
