import time

from backend.core.settings.remote_connect import ProjectTutorLimits


class ProjectBudget:
    def __init__(self, limits: ProjectTutorLimits) -> None:
        self.limits = limits
        self.calls_used = 0
        self.remaining_chars = limits.max_context_chars
        self.reading_deadline = time.monotonic() + limits.reading_seconds

    @property
    def can_read(self) -> bool:
        return (
            self.calls_used < self.limits.max_tool_calls
            and self.remaining_chars > 0
            and time.monotonic() < self.reading_deadline
        )

    def final_round(self, round_index: int) -> bool:
        return round_index == self.limits.max_rounds - 1 or not self.can_read

    def consume(self, content: str) -> str:
        budget = min(self.limits.max_result_chars, self.remaining_chars)
        if len(content) > budget:
            marker = "\n[Tool result truncated; narrow the search or read a smaller file.]"
            content = content[:max(0, budget - len(marker))] + marker[:budget]
        self.remaining_chars -= len(content)
        return content
