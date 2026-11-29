import json
import logging

import anyio
from mcp.shared.exceptions import McpError

from backend.core.helpers import ApiError
from backend.core.settings.remote_connect import ProjectTutorLimits
from backend.prompts.project import DISCONNECTED, DISCONNECTED_DURING_RESPONSE, EXPLORATION_EXHAUSTED, project_instructions
from backend.remote_connect.registry import ConnectionRegistry
from backend.schemas.llm import TutorReply
from backend.services.chat_completion import ChatCompletion
from backend.services.project_budget import ProjectBudget
from backend.services.project_toolbox import ProjectToolbox
from backend.services.tutor_reply_parser import TutorReplyParser

logger = logging.getLogger(__name__)


class ProjectTutor:
    def __init__(self, registry: ConnectionRegistry, completion: ChatCompletion, limits: ProjectTutorLimits | None = None, *, persona: str = "encouraging") -> None:
        self.registry = registry
        self.completion = completion
        self.limits = limits or ProjectTutorLimits()
        self.reply_parser = TutorReplyParser()
        self.instructions = project_instructions(persona)

    async def reply(
        self, connection_id: str, user_id: str, payload: dict
    ) -> TutorReply:
        try:
            with anyio.fail_after(self.limits.timeout_seconds):
                return await self._reply(connection_id, user_id, payload)
        except TimeoutError:
            raise ApiError(504, "llm_timeout", "Project review timed out. Try a more focused question.") from None
        except (McpError, anyio.BrokenResourceError, anyio.ClosedResourceError, anyio.EndOfStream):
            raise ApiError(409, "project_disconnected", "The local project became unavailable. Check the CLI connection.") from None
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Project tutor rejected response exception=%s", type(exc).__name__)
            raise ApiError(502, "llm_unavailable", "The project tutor returned an invalid response.") from None

    async def _reply(
        self, connection_id: str, user_id: str, payload: dict
    ) -> TutorReply:
        toolbox = ProjectToolbox(self.registry, connection_id, user_id, self.limits.tool_timeout_seconds)
        connected = toolbox.connected
        messages = [
            {"role": "system", "content": project_instructions("yoda") if payload.get("tutor_persona") == "yoda" else self.instructions},
            {"role": "user", "content": json.dumps(payload, default=str)},
        ]
        budget = ProjectBudget(self.limits)
        for round_index in range(self.limits.max_rounds):
            if connected and not toolbox.connected:
                connected = False
                messages.append({"role": "system", "content": DISCONNECTED})
            final_round = budget.final_round(round_index)
            if final_round:
                logger.warning(
                    "Project tutor finishing with available context rounds=%s tool_calls=%s context_chars=%s",
                    round_index + 1, budget.calls_used, self.limits.max_context_chars - budget.remaining_chars,
                )
                messages.append({"role": "system", "content": EXPLORATION_EXHAUSTED})
                message = await self.completion.complete(messages, toolbox.definitions, allow_tools=False)
            else:
                message = await self.completion.complete(messages, toolbox.definitions)
            calls = message.get("tool_calls") or []
            if not isinstance(calls, list):
                raise ValueError("Invalid tool calls")
            if not calls:
                if connected and not toolbox.connected:
                    connected = False
                    messages.append({"role": "system", "content": DISCONNECTED_DURING_RESPONSE})
                    continue
                return TutorReply.model_validate(
                    self.reply_parser.parse(message.get("content"))
                )
            if final_round:
                raise ApiError(502, "project_tool_limit", "The tutor did not finish after project exploration. Try a more focused question.")
            messages.append({key: value for key, value in message.items()
                             if key in {"role", "content", "tool_calls", "reasoning_content"}})
            for call in calls:
                if not budget.can_read:
                    messages.append({"role": "tool", "tool_call_id": call["id"], "content": (
                        "Tool not executed: exploration budget exhausted. Answer from existing evidence."
                    )})
                    continue
                budget.calls_used += 1
                content = budget.consume(await toolbox.execute(call))
                messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        raise ApiError(502, "project_tool_limit", "Project tool limit reached. Try a more focused question.")
