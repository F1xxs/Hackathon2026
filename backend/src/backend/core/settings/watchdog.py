from pydantic import BaseModel, Field


class WatchdogSettings(BaseModel):
    watchdog_enabled: bool = True
    watchdog_triage_model: str = ""
    watchdog_verification_model: str = ""
    watchdog_cooldown_seconds: float = Field(default=30, ge=0, le=600)
    watchdog_recheck_cooldown_seconds: float = Field(default=5, ge=0, le=600)
    watchdog_timeout_seconds: float = Field(default=60, ge=1, le=180)
    watchdog_max_pending: int = Field(default=128, ge=1, le=1024)
    watchdog_max_paths: int = Field(default=2048, ge=1, le=10000)
    watchdog_workers: int = Field(default=2, ge=1, le=8)
    watchdog_max_concurrent_per_project: int = Field(default=1, ge=1, le=8)
    watchdog_max_concurrent_per_file: int = Field(default=1, ge=1, le=4)
    watchdog_max_tool_calls: int = Field(default=6, ge=0, le=20)
    watchdog_max_context_chars: int = Field(default=24000, ge=1000, le=100000)
    watchdog_sse_keepalive_seconds: int = Field(default=15, ge=5, le=60)
