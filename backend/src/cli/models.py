from pydantic import BaseModel, ConfigDict, Field


class DirectoryArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(default=".", max_length=4096)


class ReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=4096)


class SearchArguments(DirectoryArguments):
    query: str = Field(min_length=1, max_length=256)
