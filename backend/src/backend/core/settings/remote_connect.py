from dataclasses import dataclass

from pydantic import BaseModel


class RemoteConnectSettings(BaseModel):
    remote_connect_web_url: str = "http://localhost:5173"


@dataclass(frozen=True)
class ProjectTutorLimits:
    max_rounds: int = 20
    max_tool_calls: int = 40
    max_context_chars: int = 160000
    max_result_chars: int = 24000
    timeout_seconds: float = 120
    reading_seconds: float = 60
    tool_timeout_seconds: float = 15
