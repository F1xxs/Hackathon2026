import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.core.settings.remote_connect import ProjectTutorLimits
from backend.core.settings.watchdog import WatchdogSettings
from backend.prompts.watchdog import TRIAGE, VERIFY
from backend.remote_connect.registry import ConnectionRegistry
from backend.schemas.watchdog import CodeCandidate, Verification, WatchdogProjectSettings
from backend.services.chat_completion import ChatCompletion
from backend.services.project_budget import ProjectBudget
from backend.services.project_toolbox import ProjectToolbox
from backend.watchdog.limits import MAX_VERIFICATION_TOOL_CALLS


class TriageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suspicion: str = Field(min_length=1, max_length=800)


def json_content(content: object) -> str | None:
    if not isinstance(content, str):
        return None
    value = content.strip()
    if value.startswith("```") and value.endswith("```"):
        lines = value.splitlines()
        value = "\n".join(lines[1:-1]).strip()
    return value or None


class WatchdogReviewer:
    def __init__(self, registry: ConnectionRegistry, completion: ChatCompletion, settings: WatchdogSettings) -> None:
        self.registry = registry
        self.completion = completion
        self.settings = settings

    async def triage(self, candidate: CodeCandidate, project: WatchdogProjectSettings) -> str | None:
        model = project.triage_model or self.settings.watchdog_triage_model or None
        message = await self.completion.complete(
            [
                {"role": "system", "content": TRIAGE},
                {"role": "user", "content": json.dumps(candidate.model_dump(mode="json"), ensure_ascii=False)},
            ],
            [],
            model=model,
            max_tokens=200,
        )
        content = json_content(message.get("content"))
        if content == "SKIP":
            return None
        if content is None:
            return None
        try:
            return TriageDecision.model_validate(json.loads(content)).suspicion.strip() or None
        except (json.JSONDecodeError, ValueError):
            return None

    async def verify(
        self,
        candidate: CodeCandidate,
        user_id: str,
        existing: dict[str, Any] | None,
        suspicion: str | None,
    ) -> Verification:
        toolbox = ProjectToolbox(
            self.registry,
            candidate.project_id,
            user_id,
            min(15, self.settings.watchdog_timeout_seconds),
        )
        payload = {
            "candidate": candidate.model_dump(mode="json"),
            "existing_finding": existing,
            "triage_suspicion": suspicion,
        }
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": VERIFY},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
        ]
        limits = ProjectTutorLimits(
            max_rounds=MAX_VERIFICATION_TOOL_CALLS + 1,
            max_tool_calls=MAX_VERIFICATION_TOOL_CALLS,
            max_context_chars=self.settings.watchdog_max_context_chars,
            max_result_chars=min(8000, self.settings.watchdog_max_context_chars),
            timeout_seconds=self.settings.watchdog_timeout_seconds,
            reading_seconds=max(1, self.settings.watchdog_timeout_seconds * 0.6),
            tool_timeout_seconds=min(15, self.settings.watchdog_timeout_seconds),
        )
        budget = ProjectBudget(limits)
        model = self.settings.watchdog_verification_model or None
        has_code_evidence = False
        for round_index in range(limits.max_rounds):
            final_round = budget.final_round(round_index)
            message = await self.completion.complete(
                messages,
                toolbox.definitions,
                allow_tools=not final_round,
                model=model,
                max_tokens=700,
            )
            calls = message.get("tool_calls") or []
            if not isinstance(calls, list):
                return Verification(status="unknown", message="")
            if not calls:
                if not has_code_evidence:
                    return Verification(status="unknown", message="")
                return self._verification(message.get("content"), existing is not None)
            if final_round:
                return Verification(status="unknown", message="")
            messages.append({
                key: value for key, value in message.items()
                if key in {"role", "content", "tool_calls", "reasoning_content"}
            })
            for call in calls:
                if not budget.can_read:
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": "Tool not executed: watchdog exploration budget exhausted.",
                    })
                    continue
                budget.calls_used += 1
                try:
                    content = await toolbox.execute(call)
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    return Verification(status="unknown", message="")
                has_code_evidence = has_code_evidence or self._code_evidence(call, content)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": budget.consume(content),
                })
        return Verification(status="unknown", message="")

    @staticmethod
    def _code_evidence(call: dict, content: str) -> bool:
        if call["function"]["name"] not in {"read_file", "search_files"}:
            return False
        try:
            result = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return False
        return (
            isinstance(result, dict)
            and result.get("isError", False) is False
            and bool(result.get("content") or result.get("structuredContent"))
        )

    @staticmethod
    def _verification(content: object, has_existing: bool) -> Verification:
        value = json_content(content)
        if value is None:
            return Verification(status="unknown", message="")
        try:
            result = Verification.model_validate(json.loads(value))
        except (json.JSONDecodeError, ValueError):
            return Verification(status="unknown", message="")
        if result.status == "bug" and not result.message:
            return Verification(status="unknown", message="")
        if result.status == "resolved" and not has_existing:
            return Verification(status="unknown", message="")
        return result
